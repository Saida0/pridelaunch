"""End-to-end API tests: upload -> validate -> approve -> export -> readiness -> go-live gate."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.main import app

DEMO = Path(__file__).resolve().parent.parent / "demo"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def upload(client, project_id, path_or_bytes, filename, name="Chart of Accounts"):
    data = path_or_bytes.read_bytes() if isinstance(path_or_bytes, Path) else path_or_bytes
    return client.post(f"/api/projects/{project_id}/datasets",
                       files={"file": (filename, data)}, data={"name": name})


def test_demo_project_is_seeded_at_82_3(client):
    projects = client.get("/api/projects").json()
    assert projects[0]["client_name"] == "Demo Client Ltd"
    assert projects[0]["readiness"]["score"] == 82.3
    assert projects[0]["readiness"]["can_go_live"] is False


def test_go_live_blocked_below_85(client):
    r = client.post("/api/projects/1/go-live")
    assert r.status_code == 409
    assert "below 85" in r.json()["detail"]


def test_file_with_errors_is_rejected_with_all_rule_errors(client):
    r = upload(client, 1, DEMO / "coa_with_errors.csv", "coa_with_errors.csv")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "Rejected"
    rules = sorted(e["rule"] for e in body["errors"])
    assert rules == ["BR-04", "BR-04", "BR-05", "BR-06"]
    assert any("Duplicate account code 1200" in e["message"] for e in body["errors"])
    assert any(e["row"] == 7 and e["field"] == "bin" for e in body["errors"])


def test_rejected_dataset_cannot_be_approved_or_exported(client):
    ds = client.get("/api/projects/1/datasets").json()[0]
    assert client.post(f"/api/datasets/{ds['id']}/approve", json={}).status_code == 409
    assert client.get(f"/api/datasets/{ds['id']}/export").status_code == 409


def test_clean_file_approve_export_and_go_live(client):
    r = upload(client, 1, DEMO / "coa_clean.csv", "coa_clean.csv")
    ds = r.json()
    assert ds["status"] == "Validated" and ds["row_count"] == 8 and ds["errors"] == []

    r = client.post(f"/api/datasets/{ds['id']}/approve", json={"approved_by": "Approver"})
    assert r.status_code == 200 and r.json()["status"] == "Approved"

    r = client.get(f"/api/datasets/{ds['id']}/export")
    assert r.status_code == 200
    assert r.headers["content-disposition"].endswith('prideerp_import_chart_of_accounts.csv"')
    lines = r.text.strip().splitlines()
    assert lines[0] == "code,name,parent_code,bin,debit,credit" and len(lines) == 9

    readiness = client.get("/api/projects/1/readiness").json()
    assert readiness["score"] == 89.0 and readiness["can_go_live"] is True
    assert client.post("/api/projects/1/go-live").status_code == 200


def test_xlsx_upload_is_validated(client):
    wb = Workbook()
    ws = wb.active
    ws.append(["Code", "Name", "Parent_Code", "BIN", "Debit", "Credit"])
    ws.append([1000, "Assets", None, None, 100, 0])
    ws.append([1100, "Cash", 1000, "123", 0, 100])
    buf = io.BytesIO()
    wb.save(buf)
    body = upload(client, 1, buf.getvalue(), "coa.xlsx", "COA xlsx").json()
    assert body["row_count"] == 2
    assert [e["rule"] for e in body["errors"]] == ["BR-05"]


@pytest.mark.parametrize("filename, data, message", [
    ("coa.xlsm", b"code,name\n1,a\n", "not allowed"),
    ("coa.csv", b"", "empty"),
])
def test_bad_uploads_are_refused(client, filename, data, message):
    r = upload(client, 1, data, filename)
    assert r.status_code == 400 and message in r.json()["detail"]


def test_missing_columns_reported(client):
    body = upload(client, 1, b"id,title\n1,x\n", "bad.csv").json()
    assert body["status"] == "Rejected"
    assert "Missing required column" in body["errors"][0]["message"]


def test_critical_defect_lowers_score_and_closing_restores_it(client):
    before = client.get("/api/projects/1/readiness").json()["score"]
    d = client.post("/api/projects/1/defects", json={"title": "Trial balance wrong", "severity": "Critical"}).json()
    assert client.get("/api/projects/1/readiness").json()["score"] == before - 2
    client.post(f"/api/defects/{d['id']}/close")
    assert client.get("/api/projects/1/readiness").json()["score"] == before


def test_uat_and_milestone_flow_on_new_project(client):
    p = client.post("/api/projects", json={"client_name": "ACME Foods", "required_datasets": 1}).json()
    pid = p["id"]
    assert p["readiness"]["score"] == 60.0  # empty UAT/milestones count as complete, migration 0/1
    u = client.post(f"/api/projects/{pid}/uat", json={"title": "Post invoice"}).json()
    m = client.post(f"/api/projects/{pid}/milestones", json={"name": "Kick-off"}).json()
    assert client.get(f"/api/projects/{pid}/readiness").json()["score"] == 10.0
    client.patch(f"/api/uat/{u['id']}", json={"status": "Passed"})
    client.post(f"/api/milestones/{m['id']}/sign", json={"signed_by": "Client PM"})
    assert client.post(f"/api/milestones/{m['id']}/sign", json={"signed_by": "x"}).status_code == 409
    assert client.get(f"/api/projects/{pid}/readiness").json()["score"] == 60.0
    actions = [a["action"] for a in client.get(f"/api/projects/{pid}/audit").json()]
    assert "milestone.signed" in actions and "uat.updated" in actions


def test_unknown_ids_return_404(client):
    assert client.get("/api/projects/999").status_code == 404
    assert client.get("/api/datasets/999").status_code == 404


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "PrideLaunch" in r.text
    assert client.get("/static/app.js").status_code == 200


def test_user_name_header_is_written_to_audit_log(client):
    client.post("/api/projects/1/uat", json={"title": "Check VAT report"}, headers={"X-User": "Test%20User"})
    latest = client.get("/api/projects/1/audit").json()[0]
    assert latest["action"] == "uat.added" and latest["actor"] == "Test User"
