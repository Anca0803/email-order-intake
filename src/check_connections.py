"""Day 2: tests the source and the destination without the LLM."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from gspread.exceptions import GSpreadException

from src.config import require
from src.fetch_emails import SourceError, fetch_emails
from src.input_validation import split_duplicates, validate_email
from src.reference_data import load_reference_data
from src.sheets_client import DestinationError, GoogleSheetsDestination, MockDestination

EMAILS_FILE = Path("mock_api/data/emails.json")
EVIDENCE_FILE = Path("evidence/day2_connection_check.json")
TEST_ID = "EM-9999"


def test_row() -> list[str]:
    """One row with the 15 Orders columns, clearly marked as a test."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    return [TEST_ID, now, "", "", "", "", "", "", "", "", "", "rejected",
            "connection test row, not an order", "", ""]


def main() -> None:
    parser = argparse.ArgumentParser(description="Test source and destination without the LLM")
    parser.add_argument("--source", choices=["api", "file"], default="api")
    parser.add_argument("--destination", choices=["sheets", "mock"], default="sheets")
    parser.add_argument("--write-test-row", action="store_true")
    args = parser.parse_args()

    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": args.source,
        "destination": args.destination,
    }

    # 1. Source: fetch, skip duplicates, validate
    if args.source == "api":
        raw = fetch_emails()
    else:
        raw = json.loads(EMAILS_FILE.read_text(encoding="utf-8"))
    new, duplicates = split_duplicates(raw, set())
    report["source_check"] = {
        "emails_received": len(raw),
        "duplicates_skipped": duplicates,
        "validation": {e.get("email_id"): validate_email(e)[1] or "valid" for e in new},
    }

    # 2. Destination: reference sheets + Orders tab (or the local mock)
    if args.destination == "sheets":
        ref = load_reference_data()
        report["reference_data"] = {
            "available": ref.available,
            "products": len(ref.products),
            "customers": len(ref.customers),
            "warnings": ref.warnings,
        }
        destination = GoogleSheetsDestination(require("OUTPUT_SHEET_ID"))
    else:
        destination = MockDestination()

    existing = destination.existing_email_ids()
    check = {"rows_already_in_orders": len(existing)}
    if args.write_test_row:
        if TEST_ID in existing:
            check["test_row"] = f"skipped: {TEST_ID} already there (duplicate check works)"
        else:
            destination.append_rows([test_row()])
            check["test_row"] = f"appended {TEST_ID}"
    report["destination_check"] = check

    EVIDENCE_FILE.parent.mkdir(exist_ok=True)
    EVIDENCE_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nSaved to {EVIDENCE_FILE}")


if __name__ == "__main__":
    try:
        main()
    except (SourceError, DestinationError, GSpreadException, RuntimeError) as error:
        raise SystemExit(f"Connection check failed: {error}")