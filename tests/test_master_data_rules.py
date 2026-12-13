import pytest

from app.rules.master_data_rules import (
    UploadRejected, check_upload, find_duplicate_codes, find_orphan_accounts,
    is_balanced, is_valid_bin)


# --- BIN (BR-05) ---
@pytest.mark.parametrize("value", ["0012345678901", " 0012345678901 ", "001234567-8901"])
def test_valid_bin(value):
    assert is_valid_bin(value)


@pytest.mark.parametrize("value", [None, "", "   "])
def test_empty_bin_is_allowed(value):
    assert is_valid_bin(value)


@pytest.mark.parametrize("value", ["001234567890", "00123456789012", "00123456789AB"])
def test_invalid_bin_length_or_letters(value):
    assert not is_valid_bin(value)


# --- Unique account codes (BR-04) ---
def test_no_duplicates():
    assert find_duplicate_codes(["1001", "1002", "2001"]) == []


def test_duplicates_ignore_case_and_spaces():
    assert find_duplicate_codes(["1001", "1001 ", "a10", "A10"]) == ["1001", "A10"]


def test_empty_code_list():
    assert find_duplicate_codes([]) == []


def test_orphan_parent_detected():
    rows = [{"code": "1000"}, {"code": "1001", "parent_code": "1000"},
            {"code": "2001", "parent_code": "2000"}]
    assert find_orphan_accounts(rows) == ["2001"]


# --- Opening balance (BR-06) ---
def test_balanced_with_commas():
    assert is_balanced(["1,000.50", "500"], ["1500.50"])


def test_unbalanced_by_one_paisa():
    assert not is_balanced(["100.00"], ["100.01"])


def test_empty_lists_are_balanced():
    assert is_balanced([], [])


def test_non_numeric_amount_raises():
    with pytest.raises(ValueError, match="not a number"):
        is_balanced(["abc"], ["0"])


def test_negative_amount_raises():
    with pytest.raises(ValueError, match="negative"):
        is_balanced(["-5"], ["-5"])


# --- Upload limits (FR-08) ---
def test_valid_upload_passes():
    check_upload("coa.xlsx", 2048, 1200)


def test_upload_exactly_at_limits_passes():
    check_upload("items.CSV", 10 * 1024 * 1024, 50_000)


@pytest.mark.parametrize("name, size, rows, message", [
    ("coa.xlsm", 100, 10, "not allowed"),
    ("coa", 100, 10, "not allowed"),
    ("coa.xlsx", 0, 0, "empty"),
    ("coa.xlsx", 10 * 1024 * 1024 + 1, 10, "10 MB"),
    ("coa.xlsx", 100, 50_001, "50,000"),
])
def test_upload_rejected(name, size, rows, message):
    with pytest.raises(UploadRejected, match=message):
        check_upload(name, size, rows)
