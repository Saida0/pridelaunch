# PrideLaunch – ERP Implementation & Data Migration Control Center

A working web app for running a PrideERP implementation:

1. **Upload** client master data (CSV or XLSX, up to 10 MB / 50,000 rows – FR-08)
2. **Validate** it with the business rules: unique account codes and parent exists (BR-04),
   13-digit BIN (BR-05), total debit = total credit (BR-06). Every error shows the rule and row number.
3. **Approve** a clean dataset (files with errors stay *Rejected* and cannot be approved)
4. **Export** the PrideERP import file (CSV) for approved datasets
5. Track **UAT** test cases, **milestone sign-off** and **critical defects**
6. See the **Go-Live Readiness Score (0–100)** live; the go-live request is blocked below **85** (BR-03)
7. Every action is written to an **audit log**

Score = 40% data migration + 30% UAT + 20% milestones + 10% critical defects (5+ open = 0).

## Tech stack

| Layer    | Used here                                     |
|----------|-----------------------------------------------|
| Backend  | Python, FastAPI, SQLAlchemy 2                 |
| Database | SQLite by default; PostgreSQL 16 via `DATABASE_URL` |
| Frontend | HTML, CSS, JavaScript (served by FastAPI)     |
| Tests    | pytest (50 tests)                             |

## Run it (Windows, macOS or Linux)

You need Python 3.10 or newer.

```bash
# 1. open a terminal in this folder (pridelaunch-app)
python -m venv .venv

# 2. activate it
#    Windows:      .venv\Scripts\activate
#    macOS/Linux:  source .venv/bin/activate

# 3. install packages
pip install -r requirements.txt

# 4. start the server
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** in your browser. API docs (Swagger) are at **http://127.0.0.1:8000/docs**.

The first start creates `pridelaunch.db` and a sample project, **Demo Client Ltd**, at score **82.3**
(5 of 6 datasets approved, 40/50 UAT passed, 3/4 milestones signed). Delete `pridelaunch.db` to start fresh.

### 2-minute demo script

Type your name in the **You** box at the top (it is used for approvals, sign-offs and the audit log).

1. Click **Upload coa_with_errors.csv** (or upload `demo/coa_with_errors.csv`) → 4 errors (duplicate code 1200, missing parent 3000, short BIN, unbalanced), status *Rejected*.
2. Click **Upload coa_clean.csv** → 0 errors, status *Validated*.
3. Click **Approve** → score goes from 82.3 to **89**.
4. Click **Export** → downloads `prideerp_import_chart_of_accounts.csv`.
5. Click **Request go-live** → allowed (89 ≥ 85).
6. Defects tab → log 3 *Critical* defects → score drops to 83, go-live is blocked again.
7. Audit log tab shows every step.

### Offline demo (no Python needed)

`offline-demo/pridelaunch_demo.html` is the same page with an in-browser copy of the API
(`offline-demo/mock-api.js`). Double-click it to open. Data is kept in memory only, and Excel
files need internet (the page loads SheetJS from a CDN). Rebuild it after changing the frontend:
`python offline-demo/build_demo.py`.

### Run the tests

```bash
pytest
```

36 unit tests for the rules and score (from the starter code) + 14 API tests for the full
upload → validate → approve → export → go-live flow.

### Use PostgreSQL instead of SQLite (optional)

```bash
pip install "psycopg[binary]"
# create an empty database called pridelaunch first, then:
#   macOS/Linux:
export DATABASE_URL="postgresql+psycopg://USER:PASSWORD@localhost:5432/pridelaunch"
#   Windows (PowerShell):
#   $env:DATABASE_URL="postgresql+psycopg://USER:PASSWORD@localhost:5432/pridelaunch"
uvicorn app.main:app --reload
```

Or with Docker: `docker compose up --build` (starts PostgreSQL 16 and the app on port 8000).

## Project structure

```
app/
  main.py                      API routes + serves the web page
  db.py, models.py             database connection and tables
  rules/master_data_rules.py   BR-04, BR-05, BR-06, FR-08 rules (unchanged from starter)
  services/readiness_service.py  readiness score + go-live gate (unchanged from starter)
  services/validation_service.py reads CSV/XLSX and applies the rules row by row
  static/                      index.html, app.js, style.css, sample files
demo/                          sample CSV files + the original command-line demo
offline-demo/                  single-file browser demo and its build script
tests/                         pytest tests
```

## API summary

| Method | Path | What it does |
|---|---|---|
| GET/POST | `/api/projects` | list / create projects |
| GET/PATCH | `/api/projects/{id}` | project with readiness; change required datasets |
| GET | `/api/projects/{id}/readiness` | score, parts, can_go_live |
| POST | `/api/projects/{id}/go-live` | go-live gate (409 if score < 85) |
| GET/POST | `/api/projects/{id}/datasets` | list / upload + validate a file |
| GET | `/api/datasets/{id}` | errors + first 50 rows |
| POST | `/api/datasets/{id}/approve` | approve (409 if it has errors) |
| GET | `/api/datasets/{id}/export` | PrideERP import CSV (approved only) |
| GET/POST, PATCH | `/api/projects/{id}/uat`, `/api/uat/{id}` | UAT cases |
| GET/POST, POST | `/api/projects/{id}/milestones`, `/api/milestones/{id}/sign` | milestones |
| GET/POST, POST | `/api/projects/{id}/defects`, `/api/defects/{id}/close` | defects |
| GET | `/api/projects/{id}/audit` | audit log |

## Not built yet (future work)

Login and roles (consultant / client approver; today the name in the **You** box is trusted), Next.js frontend, background jobs (Celery + Redis)
for very large files, file storage in MinIO, Nginx + ModSecurity in front.
