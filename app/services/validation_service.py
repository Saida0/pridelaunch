"""Turn an uploaded master data file into rows and a list of rule errors.

Uses the tested rules in app.rules.master_data_rules unchanged; this module only
parses files and maps each rule result to a readable error with its row number.
"""

import csv
import io
import os

from app.rules.master_data_rules import (
    UploadRejected, check_upload, find_duplicate_codes, find_orphan_accounts,
    is_balanced, is_valid_bin)

REQUIRED_COLUMNS = {"code", "name"}


def parse_file(filename: str, content: bytes) -> list[dict]:
    """Read a CSV or XLSX file into a list of dicts with lower-case column names."""
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".csv":
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        rows = [dict(r) for r in reader]
    elif ext == ".xlsx":
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises several error types for bad files
            raise UploadRejected(f"could not read Excel file: {exc}") from exc
        sheet = wb.worksheets[0]
        values = list(sheet.iter_rows(values_only=True))
        if not values:
            return []
        header = ["" if h is None else str(h) for h in values[0]]
        rows = []
        for line in values[1:]:
            if line is None or all(v is None or str(v).strip() == "" for v in line):
                continue
            rows.append({header[i]: "" if v is None else _cell_text(v)
                         for i, v in enumerate(line) if i < len(header)})
    else:
        rows = []  # check_upload rejects the extension before this matters
    return [{(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else v
             for k, v in r.items()} for r in rows]


def _cell_text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def validate_upload(filename: str, content: bytes) -> tuple[list[dict], list[dict]]:
    """Return (rows, errors). Raises UploadRejected if the file breaks FR-08."""
    if os.path.splitext(filename)[1].lower() in {".csv", ".xlsx"} and content:
        rows = parse_file(filename, content)
    else:
        rows = []
    check_upload(filename, len(content), len(rows))
    return rows, validate_rows(rows)


def validate_rows(rows: list[dict]) -> list[dict]:
    """Run every rule that applies to the columns present. Row numbers match the file (header = row 1)."""
    errors: list[dict] = []

    def add(rule: str, message: str, row: int | None = None, field: str | None = None):
        errors.append({"rule": rule, "row": row, "field": field, "message": message})

    if not rows:
        add("FR-08", "File has no data rows")
        return errors

    columns = set(rows[0].keys())
    missing = REQUIRED_COLUMNS - columns
    if missing:
        add("FR-08", f"Missing required column(s): {', '.join(sorted(missing))}")
        return errors

    for i, r in enumerate(rows, start=2):
        if not str(r.get("code") or "").strip():
            add("BR-04", "Account code is empty", i, "code")

    coded = [r for r in rows if str(r.get("code") or "").strip()]
    for dup in find_duplicate_codes([r["code"] for r in coded]):
        lines = [i for i, r in enumerate(rows, start=2)
                 if str(r.get("code") or "").strip().upper() == dup]
        add("BR-04", f"Duplicate account code {dup} (rows {', '.join(map(str, lines))})",
            lines[-1], "code")

    if "parent_code" in columns:
        for code in find_orphan_accounts(coded):
            line = next(i for i, r in enumerate(rows, start=2) if r.get("code") == code)
            parent = rows[line - 2]["parent_code"]
            add("BR-04", f"Parent account {parent} not found for {code}", line, "parent_code")

    if "bin" in columns:
        for i, r in enumerate(rows, start=2):
            if not is_valid_bin(r.get("bin")):
                add("BR-05", f"BIN must be 13 digits: {r.get('code')} has '{r.get('bin')}'", i, "bin")

    if "debit" in columns and "credit" in columns:
        debits = [str(r.get("debit") or "0") for r in rows]
        credits = [str(r.get("credit") or "0") for r in rows]
        try:
            if not is_balanced(debits, credits):
                add("BR-06", "Opening balance not balanced: total debit is not equal to total credit")
        except ValueError as exc:
            add("BR-06", f"Bad amount: {exc}")

    return errors
