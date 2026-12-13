"""Validation rules for ERP master data rows (BR-04, BR-05, BR-06, FR-08)."""

from decimal import Decimal, InvalidOperation

BIN_LENGTH = 13
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_ROWS = 50_000
ALLOWED_EXTENSIONS = {".xlsx", ".csv"}


class UploadRejected(Exception):
    """Raised when an uploaded file breaks FR-08."""


def is_valid_bin(value: str | None) -> bool:
    """Return True if value is empty or a 13-digit BIN (BR-05)."""
    if value is None or value.strip() == "":
        return True
    cleaned = value.strip().replace("-", "")
    return len(cleaned) == BIN_LENGTH and cleaned.isdigit()


def find_duplicate_codes(codes: list[str]) -> list[str]:
    """Return account codes that appear more than once, ignoring case and spaces (BR-04)."""
    seen: set[str] = set()
    duplicates: list[str] = []
    for code in codes:
        key = code.strip().upper()
        if key in seen and key not in duplicates:
            duplicates.append(key)
        seen.add(key)
    return duplicates


def find_orphan_accounts(rows: list[dict]) -> list[str]:
    """Return codes whose parent_code is not in the file (BR-04)."""
    codes = {r["code"].strip().upper() for r in rows}
    return [r["code"] for r in rows
            if r.get("parent_code") and r["parent_code"].strip().upper() not in codes]


def is_balanced(debits: list[str], credits: list[str]) -> bool:
    """Return True if total debits equal total credits (BR-06).

    Raises:
        ValueError: If an amount is not a number or is negative.
    """
    def total(values: list[str]) -> Decimal:
        result = Decimal("0")
        for v in values:
            try:
                amount = Decimal(str(v).replace(",", ""))
            except InvalidOperation as exc:
                raise ValueError(f"not a number: {v!r}") from exc
            if amount < 0:
                raise ValueError(f"negative amount: {v!r}")
            result += amount
        return result
    return total(debits) == total(credits)


def check_upload(filename: str, size_bytes: int, row_count: int) -> None:
    """Raise UploadRejected if the file breaks FR-08 limits."""
    ext = filename[filename.rfind("."):].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected(f"file type {ext or '(none)'} is not allowed")
    if size_bytes <= 0:
        raise UploadRejected("file is empty")
    if size_bytes > MAX_UPLOAD_BYTES:
        raise UploadRejected("file is larger than 10 MB")
    if row_count > MAX_UPLOAD_ROWS:
        raise UploadRejected("file has more than 50,000 rows")
