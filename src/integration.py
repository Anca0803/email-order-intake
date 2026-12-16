"""Runs the pipeline end to end:
inbox -> guard 1 -> LLM -> guard 2 -> business rules -> guard 3 -> Orders sheet."""
import argparse
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

from src.business_rules import build_rows, make_row
from src.config import require
from src.fetch_emails import SourceError, fetch_emails
from src.input_validation import split_duplicates, validate_email
from src.llm_extract import LLMCallError, extract_order
from src.output_validation import check_grounding, parse_llm_output, validate_row
from src.reference_data import load_reference_data
from src.sheets_client import DestinationError, GoogleSheetsDestination, MockDestination
from src.attachments import AttachmentError, read_csv_items

OUTBOX = Path("output/failed_outbox.json")


def ask_llm(email, products, log):
    """One LLM call, plus ONE retry if the answer breaks the LLM contract."""
    reason = None
    for attempt in (1, 2):
        raw = extract_order(email, products)  # may raise LLMCallError
        log["llm_raw"].append(raw)
        output, reason = parse_llm_output(raw)  # guard 2
        if output:
            return output, None
    return None, reason

def add_attachment_items(email, output):
    """Python reads .csv attachments; their items join the LLM's items."""
    items, problems = list(output.items), []
    for attachment in email.attachments:
        if not attachment.filename.lower().endswith(".csv"):
            problems.append(f"attachment not read: {attachment.filename}")
            continue
        try:
            items += read_csv_items(attachment.url)
        except AttachmentError as error:
            problems.append(str(error))
    return output.model_copy(update={"items": items}), problems


def process_email(raw_email, ref, today):
    """Turn one email into Orders rows. Returns (rows, log entry)."""
    started = time.perf_counter()
    log = {"email_id": raw_email.get("email_id"), "llm_raw": []}

    email, reason = validate_email(raw_email)  # guard 1
    if reason:
        rows = [make_row(str(raw_email.get("email_id", "")), "", "rejected", [reason])]
    else:
        try:
            output, reason = ask_llm(email, ref.products, log)
        except LLMCallError as error:
            log["result"] = f"not processed, tried again next run: {error}"
            return [], log  # contract: nothing written for this email
        received = email.received_at.strftime("%Y-%m-%d %H:%M")
        if reason:
            rows = [make_row(email.email_id, received, "rejected", [reason])]
        else:
            grounding = check_grounding(output, email.body, email.received_at.date())
            output, attachment_problems = add_attachment_items(email, output)
            rows = build_rows(email, output, ref, grounding + attachment_problems, today)  # Python decides

    log["result"] = reason or ", ".join(sorted({row[11] for row in rows}))
    log["seconds"] = round(time.perf_counter() - started, 2)
    return rows, log


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Order Intake pipeline")
    parser.add_argument("--destination", choices=["sheets", "mock"], default="sheets")
    args = parser.parse_args()
    started = datetime.now(timezone.utc)

    ref = load_reference_data()
    for warning in ref.warnings:
        print("warning:", warning)
    if args.destination == "sheets":
        try:
            destination = GoogleSheetsDestination(require("OUTPUT_SHEET_ID"))
        except Exception as error:
            print("Cannot open the 'Order intake' sheet. Check OUTPUT_SHEET_ID in .env "
                  f"and that the sheet is shared with the service account. ({type(error).__name__})")
            return
    else:
        destination = MockDestination()

    # Skip emails already in Orders (earlier runs) or repeated in this batch
    try:
        inbox = fetch_emails()
    except SourceError as error:
        print(f"Cannot read the mailbox. Is the mock server running? ({error})")
        return
    emails, duplicates = split_duplicates(inbox, destination.existing_email_ids())
    for email_id in duplicates:
        print(f"{email_id} -> skipped: duplicate")

    to_send, run_log = [], []
    for raw_email in emails:
        rows, log = process_email(raw_email, ref, date.today())
        for row in rows:
            problem = validate_row(row)  # guard 3: only valid rows are sent
            if problem:
                log.setdefault("not_sent", []).append(problem)
            else:
                to_send.append(row)
        print(f"{log['email_id']} -> {log['result']}")
        run_log.append(log)

    if to_send:
        try:
            destination.append_rows(to_send)
            print(f"\n{len(to_send)} rows added to Orders")
        except DestinationError as error:
            OUTBOX.parent.mkdir(exist_ok=True)
            OUTBOX.write_text(json.dumps(to_send, indent=2), encoding="utf-8")
            print(f"\nDestination failed. {len(to_send)} rows saved to {OUTBOX}: {error}")

    report = {
        "started_at": started.isoformat(timespec="seconds"),
        "destination": args.destination,
        "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
        "duplicates_skipped": duplicates,
        "reference_warnings": ref.warnings,
        "rows_sent": len(to_send),
        "emails": run_log,
    }
    path = Path("evidence") / f"run_{started:%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Run log saved to {path}")


if __name__ == "__main__":
    main()
 
