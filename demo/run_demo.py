"""PrideLaunch demo: client master data file in, validation report or PrideERP import file out.

Usage (from the pridelaunch-starter folder):
    python demo/run_demo.py demo/coa_with_errors.csv
    python demo/run_demo.py demo/coa_clean.csv
"""

import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rules.master_data_rules import (  # noqa: E402
    UploadRejected, check_upload, find_duplicate_codes, find_orphan_accounts,
    is_balanced, is_valid_bin)
from app.services.readiness_service import (  # noqa: E402
    ReadinessInput, calculate_readiness, can_go_live)


def main(path: str) -> int:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    print(f"\nINPUT : {os.path.basename(path)} ({len(rows)} rows)")

    try:
        check_upload(path, os.path.getsize(path), len(rows))
    except UploadRejected as exc:
        print(f"REJECTED: {exc}")
        return 1

    errors = []
    for code in find_duplicate_codes([r["code"] for r in rows]):
        errors.append(f"Duplicate account code: {code}")
    for code in find_orphan_accounts(rows):
        errors.append(f"Parent account missing for: {code}")
    for r in rows:
        if not is_valid_bin(r.get("bin")):
            errors.append(f"BIN must be 13 digits: {r['code']} has '{r['bin']}'")
    try:
        if not is_balanced([r["debit"] or "0" for r in rows], [r["credit"] or "0" for r in rows]):
            errors.append("Opening balance not balanced: total debit != total credit")
    except ValueError as exc:
        errors.append(f"Bad amount: {exc}")

    print("CHECK : duplicate codes, parent accounts, BIN, debit = credit")
    if errors:
        print(f"OUTPUT: {len(errors)} error(s) - dataset stays in 'Rejected'")
        for e in errors:
            print(f"   x {e}")
        approved = 0
    else:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(path)), "output")
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, "prideerp_import_coa.csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        print("OUTPUT: 0 errors - dataset 'Approved'")
        print(f"   PrideERP import file written: demo/output/{os.path.basename(out)}")
        approved = 1

    # Example project: 6 datasets needed (5 approved + this one), 40/50 UAT passed, 3/4 milestones signed.
    score = calculate_readiness(ReadinessInput(5 + approved, 6, 40, 50, 3, 4, 0))
    print(f"\nGo-Live Readiness Score: {score} / 100 -> "
          f"{'Go-Live allowed' if can_go_live(score) else 'not ready (needs 85)'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "demo/coa_with_errors.csv"))
