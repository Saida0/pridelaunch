"""PrideLaunch API: upload master data, validate, approve, export, UAT, milestones, readiness.

Run:  uvicorn app.main:app --reload   then open http://127.0.0.1:8000
API docs (Swagger): http://127.0.0.1:8000/docs
"""

import csv
import io
import os
from contextlib import asynccontextmanager
from contextvars import ContextVar
from urllib.parse import unquote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Base, SessionLocal, engine, get_db
from app.models import AuditLog, Dataset, Defect, Milestone, Project, UatCase, now
from app.rules.master_data_rules import MAX_UPLOAD_BYTES, UploadRejected
from app.services.readiness_service import (
    GO_LIVE_MIN_SCORE, ReadinessInput, calculate_readiness, can_go_live)
from app.services.validation_service import validate_upload

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
current_user: ContextVar[str] = ContextVar("current_user", default="consultant")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(engine)
    if os.getenv("PRIDELAUNCH_SEED", "1") == "1":
        with SessionLocal() as db:
            seed_demo_project(db)
    yield


app = FastAPI(title="PrideLaunch API", version="1.0.0", lifespan=lifespan,
              description="ERP implementation and data migration control center")


@app.middleware("http")
async def remember_user(request: Request, call_next):
    """The page sends the user's name in X-User; it is written to the audit log. (No login yet.)"""
    name = unquote(request.headers.get("x-user") or "").strip()[:100]
    token = current_user.set(name or "consultant")
    try:
        return await call_next(request)
    finally:
        current_user.reset(token)


# ---------- request bodies ----------
class ProjectIn(BaseModel):
    client_name: str = Field(min_length=1, max_length=200)
    erp_module: str = "Accounts"
    required_datasets: int = Field(default=6, ge=0, le=100)


class ProjectUpdate(BaseModel):
    required_datasets: int = Field(ge=0, le=100)


class ApproveIn(BaseModel):
    approved_by: str = Field(default="Consultant", min_length=1, max_length=100)


class UatIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class UatUpdate(BaseModel):
    status: str = Field(pattern="^(Pending|Passed|Failed)$")


class MilestoneIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class SignIn(BaseModel):
    signed_by: str = Field(min_length=1, max_length=100)


class DefectIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    severity: str = Field(default="Critical", pattern="^(Critical|Major|Minor)$")


# ---------- helpers ----------
def audit(db: Session, project_id: int | None, action: str, detail: str = "", actor: str | None = None):
    db.add(AuditLog(project_id=project_id, action=action, detail=detail, actor=actor or current_user.get()))


def get_or_404(db: Session, model, obj_id: int):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(404, f"{model.__name__} {obj_id} not found")
    return obj


def dataset_summary(d: Dataset) -> dict:
    return {"id": d.id, "project_id": d.project_id, "name": d.name, "filename": d.filename,
            "status": d.status, "row_count": d.row_count, "error_count": len(d.errors or []),
            "uploaded_at": d.uploaded_at, "approved_by": d.approved_by, "approved_at": d.approved_at}


def readiness_for(db: Session, project: Project) -> dict:
    approved_names = {d.name.strip().lower() for d in project.datasets if d.status == "Approved"}
    approved = min(len(approved_names), project.required_datasets)
    uat_total = len(project.uat_cases)
    uat_passed = sum(1 for u in project.uat_cases if u.status == "Passed")
    due = [m for m in project.milestones if m.due]
    signed = sum(1 for m in due if m.signed_at)
    critical = sum(1 for d in project.defects if d.is_open and d.severity == "Critical")
    data = ReadinessInput(approved, project.required_datasets, uat_passed, uat_total,
                          signed, len(due), critical)
    score = calculate_readiness(data)
    return {"score": score, "can_go_live": can_go_live(score), "gate": GO_LIVE_MIN_SCORE,
            "inputs": vars(data),
            "parts": {"migration": {"weight": 40, "done": approved, "total": project.required_datasets},
                      "uat": {"weight": 30, "done": uat_passed, "total": uat_total},
                      "milestones": {"weight": 20, "done": signed, "total": len(due)},
                      "critical_defects": {"weight": 10, "open": critical, "cap": 5}}}


def project_dict(db: Session, p: Project) -> dict:
    return {"id": p.id, "client_name": p.client_name, "erp_module": p.erp_module,
            "required_datasets": p.required_datasets, "created_at": p.created_at,
            "readiness": readiness_for(db, p)}


# ---------- projects ----------
@app.get("/api/projects")
def list_projects(db: Session = Depends(get_db)):
    return [project_dict(db, p) for p in db.scalars(select(Project).order_by(Project.id))]


@app.post("/api/projects", status_code=201)
def create_project(body: ProjectIn, db: Session = Depends(get_db)):
    p = Project(**body.model_dump())
    db.add(p)
    db.flush()
    audit(db, p.id, "project.created", p.client_name)
    db.commit()
    return project_dict(db, p)


@app.get("/api/projects/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db)):
    return project_dict(db, get_or_404(db, Project, project_id))


@app.patch("/api/projects/{project_id}")
def update_project(project_id: int, body: ProjectUpdate, db: Session = Depends(get_db)):
    p = get_or_404(db, Project, project_id)
    p.required_datasets = body.required_datasets
    audit(db, p.id, "project.updated", f"required datasets = {body.required_datasets}")
    db.commit()
    return project_dict(db, p)


@app.get("/api/projects/{project_id}/readiness")
def get_readiness(project_id: int, db: Session = Depends(get_db)):
    return readiness_for(db, get_or_404(db, Project, project_id))


@app.post("/api/projects/{project_id}/go-live")
def request_go_live(project_id: int, db: Session = Depends(get_db)):
    """Go-live gate (BR-03): refused unless the readiness score is at least 85."""
    p = get_or_404(db, Project, project_id)
    r = readiness_for(db, p)
    if not r["can_go_live"]:
        audit(db, p.id, "golive.refused", f"score {r['score']} < {GO_LIVE_MIN_SCORE}")
        db.commit()
        raise HTTPException(409, f"Go-live blocked: score {r['score']} is below {GO_LIVE_MIN_SCORE}")
    audit(db, p.id, "golive.approved", f"score {r['score']}")
    db.commit()
    return {"message": f"Go-live approved with score {r['score']}", "readiness": r}


@app.get("/api/projects/{project_id}/audit")
def get_audit(project_id: int, db: Session = Depends(get_db)):
    get_or_404(db, Project, project_id)
    logs = db.scalars(select(AuditLog).where(AuditLog.project_id == project_id)
                      .order_by(AuditLog.id.desc()).limit(200))
    return [{"id": a.id, "actor": a.actor, "action": a.action, "detail": a.detail, "at": a.at}
            for a in logs]


# ---------- datasets: upload, validate, approve, export ----------
@app.get("/api/projects/{project_id}/datasets")
def list_datasets(project_id: int, db: Session = Depends(get_db)):
    p = get_or_404(db, Project, project_id)
    return [dataset_summary(d) for d in sorted(p.datasets, key=lambda d: d.id, reverse=True)]


@app.post("/api/projects/{project_id}/datasets", status_code=201)
async def upload_dataset(project_id: int, file: UploadFile = File(...),
                         name: str = Form("Chart of Accounts"), db: Session = Depends(get_db)):
    p = get_or_404(db, Project, project_id)
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    filename = os.path.basename(file.filename or "upload")
    try:
        rows, errors = validate_upload(filename, content)
    except UploadRejected as exc:
        audit(db, p.id, "dataset.rejected_upload", f"{filename}: {exc}")
        db.commit()
        raise HTTPException(400, f"Upload rejected: {exc}") from exc
    d = Dataset(project_id=p.id, name=name.strip() or "Dataset", filename=filename,
                status="Rejected" if errors else "Validated", row_count=len(rows),
                columns=list(rows[0].keys()) if rows else [], rows=rows, errors=errors)
    db.add(d)
    db.flush()
    audit(db, p.id, "dataset.uploaded", f"{d.name} ({filename}): {len(rows)} rows, {len(errors)} errors")
    db.commit()
    return {**dataset_summary(d), "errors": errors}


@app.get("/api/datasets/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db)):
    d = get_or_404(db, Dataset, dataset_id)
    return {**dataset_summary(d), "columns": d.columns, "errors": d.errors, "preview": d.rows[:50]}


@app.post("/api/datasets/{dataset_id}/approve")
def approve_dataset(dataset_id: int, body: ApproveIn, db: Session = Depends(get_db)):
    d = get_or_404(db, Dataset, dataset_id)
    if d.status == "Approved":
        raise HTTPException(409, "Dataset is already approved")
    if d.errors:
        raise HTTPException(409, f"Dataset has {len(d.errors)} validation error(s); fix the file and upload again")
    d.status, d.approved_by, d.approved_at = "Approved", body.approved_by, now()
    audit(db, d.project_id, "dataset.approved", d.name, actor=body.approved_by)
    db.commit()
    return dataset_summary(d)


@app.get("/api/datasets/{dataset_id}/export")
def export_dataset(dataset_id: int, db: Session = Depends(get_db)):
    """Return the PrideERP import file (CSV). Only approved datasets can be exported."""
    d = get_or_404(db, Dataset, dataset_id)
    if d.status != "Approved":
        raise HTTPException(409, "Only approved datasets can be exported")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=d.columns, extrasaction="ignore")
    w.writeheader()
    w.writerows(d.rows)
    audit(db, d.project_id, "dataset.exported", d.name)
    db.commit()
    slug = "".join(c if c.isalnum() else "_" for c in d.name.lower()).strip("_") or "dataset"
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="prideerp_import_{slug}.csv"'})


@app.delete("/api/datasets/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)):
    d = get_or_404(db, Dataset, dataset_id)
    if d.status == "Approved":
        raise HTTPException(409, "Approved datasets cannot be deleted")
    audit(db, d.project_id, "dataset.deleted", d.name)
    db.delete(d)
    db.commit()


# ---------- UAT ----------
@app.get("/api/projects/{project_id}/uat")
def list_uat(project_id: int, db: Session = Depends(get_db)):
    p = get_or_404(db, Project, project_id)
    return [{"id": u.id, "title": u.title, "status": u.status} for u in sorted(p.uat_cases, key=lambda u: u.id)]


@app.post("/api/projects/{project_id}/uat", status_code=201)
def add_uat(project_id: int, body: UatIn, db: Session = Depends(get_db)):
    get_or_404(db, Project, project_id)
    u = UatCase(project_id=project_id, title=body.title)
    db.add(u)
    audit(db, project_id, "uat.added", body.title)
    db.commit()
    return {"id": u.id, "title": u.title, "status": u.status}


@app.patch("/api/uat/{uat_id}")
def update_uat(uat_id: int, body: UatUpdate, db: Session = Depends(get_db)):
    u = get_or_404(db, UatCase, uat_id)
    u.status = body.status
    audit(db, u.project_id, "uat.updated", f"{u.title}: {body.status}")
    db.commit()
    return {"id": u.id, "title": u.title, "status": u.status}


# ---------- milestones ----------
def milestone_dict(m: Milestone) -> dict:
    return {"id": m.id, "name": m.name, "due": m.due, "signed_by": m.signed_by, "signed_at": m.signed_at}


@app.get("/api/projects/{project_id}/milestones")
def list_milestones(project_id: int, db: Session = Depends(get_db)):
    p = get_or_404(db, Project, project_id)
    return [milestone_dict(m) for m in sorted(p.milestones, key=lambda m: m.id)]


@app.post("/api/projects/{project_id}/milestones", status_code=201)
def add_milestone(project_id: int, body: MilestoneIn, db: Session = Depends(get_db)):
    get_or_404(db, Project, project_id)
    m = Milestone(project_id=project_id, name=body.name)
    db.add(m)
    audit(db, project_id, "milestone.added", body.name)
    db.commit()
    return milestone_dict(m)


@app.post("/api/milestones/{milestone_id}/sign")
def sign_milestone(milestone_id: int, body: SignIn, db: Session = Depends(get_db)):
    m = get_or_404(db, Milestone, milestone_id)
    if m.signed_at:
        raise HTTPException(409, "Milestone is already signed off")
    m.signed_by, m.signed_at = body.signed_by, now()
    audit(db, m.project_id, "milestone.signed", m.name, actor=body.signed_by)
    db.commit()
    return milestone_dict(m)


# ---------- defects ----------
def defect_dict(d: Defect) -> dict:
    return {"id": d.id, "title": d.title, "severity": d.severity, "is_open": d.is_open}


@app.get("/api/projects/{project_id}/defects")
def list_defects(project_id: int, db: Session = Depends(get_db)):
    p = get_or_404(db, Project, project_id)
    return [defect_dict(d) for d in sorted(p.defects, key=lambda d: d.id)]


@app.post("/api/projects/{project_id}/defects", status_code=201)
def add_defect(project_id: int, body: DefectIn, db: Session = Depends(get_db)):
    get_or_404(db, Project, project_id)
    d = Defect(project_id=project_id, title=body.title, severity=body.severity)
    db.add(d)
    audit(db, project_id, "defect.opened", f"[{body.severity}] {body.title}")
    db.commit()
    return defect_dict(d)


@app.post("/api/defects/{defect_id}/close")
def close_defect(defect_id: int, db: Session = Depends(get_db)):
    d = get_or_404(db, Defect, defect_id)
    d.is_open = False
    audit(db, d.project_id, "defect.closed", d.title)
    db.commit()
    return defect_dict(d)


# ---------- demo data ----------
def seed_demo_project(db: Session) -> None:
    """Create one example project the first time the app starts on an empty database."""
    if db.scalar(select(Project.id).limit(1)) is not None:
        return
    p = Project(client_name="Demo Client Ltd", erp_module="Accounts", required_datasets=6)
    db.add(p)
    db.flush()
    for i, name in enumerate(["Customers", "Suppliers", "Items", "Warehouses", "Employees"]):
        db.add(Dataset(project_id=p.id, name=name, filename=f"{name.lower()}.xlsx", status="Approved",
                       row_count=0, columns=["code", "name"], rows=[], errors=[],
                       approved_by="Consultant", approved_at=now()))
    for i in range(50):
        db.add(UatCase(project_id=p.id, title=f"UAT-{i + 1:02d}", status="Passed" if i < 40 else "Pending"))
    for i, name in enumerate(["Kick-off", "Data templates agreed", "Data migration complete", "UAT sign-off"]):
        signed = i < 3
        db.add(Milestone(project_id=p.id, name=name, signed_by="Client PM" if signed else None,
                         signed_at=now() if signed else None))
    audit(db, p.id, "project.created", "Demo Client Ltd (sample data)", actor="system")
    db.commit()


# ---------- frontend ----------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
