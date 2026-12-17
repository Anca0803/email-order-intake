# Order Email Automation: from sales inbox emails to a pre-checked order list in Google Sheets

Reads customer emails automatically, checks every order against prices, customers and credit, and prepares a pre-checked list, so order processing specialists stop retyping orders by hand.

**Fictional company:** NordSound Distribution, a music-gear wholesaler. All data is synthetic.

```
📧 Mock inbox (FastAPI) → [input checks] → 🤖 OpenAI (reads email text only)
   → [output checks] → 🐍 Python business rules (prices, customers, credit)
   → [row checks] → 📊 Google Sheet "Order intake" (append only)
```

- The LLM only reads the email text and returns JSON: request type, items, quantities, dates.
- Python decides everything else: customer, prices, promos, overdue and credit checks, priority and `check_result`.
- Every step has a contract in `contracts.md`. Rules for coding agents are in `agents.md`.

## Quick start

Tested on Windows with Git Bash and Python 3.12.

```bash
# 1. Install
git clone https://github.com/Anca0803/email-order-intake.git
cd email-order-intake
python -m venv .venv
source .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

# 2. Configure
cp .env.example .env                 # then fill in the values (see below)

# 3. Start the mock inbox (terminal 1, leave it running)
python -m uvicorn mock_api.app:app

# 4. Run the pipeline (terminal 2)
python -m src.integration                        # writes to the Google Sheet
python -m src.integration --destination mock     # writes to output/mock_orders.json instead

# 5. Run the tests (no API keys needed)
python -m pytest -v
```

Package versions are pinned in `requirements.txt`.

## What you need in `.env`

| Variable | What it is |
|---|---|
| `OPENAI_API_KEY` | Your OpenAI key |
| `OPENAI_MODEL` | Model name, e.g. gpt-6-luna |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | Path to the service account JSON key, stored outside the repo |
| `PRODUCTS_SHEET_ID`, `CUSTOMERS_SHEET_ID` | Reference sheets (read-only) |
| `OUTPUT_SHEET_ID` | The "Order intake" sheet with an Orders tab |
| `MAILBOX_API_URL` | `http://127.0.0.1:8000` |

Share the three Google Sheets with the service account email: Viewer on the two reference sheets, Editor on the output sheet.

## What happens to each email

| check_result | Meaning | Example |
|---|---|---|
| `ready` | All checks passed, can be processed | EM-0001 (items in the email text), EM-0021 (items from a CSV attachment) |
| `needs_review` | A person must look first; the reason is in notes | EM-0022 price mismatch, EM-0023 overdue customer, EM-0024 complaint (priority 1) |
| `not_an_order` | A question or other message | EM-0009 stock question |
| `rejected` | Broken input, never sent to the LLM | EM-0016 empty body, EM-0017 date as a number |

## Reliability

- **Duplicates:** emails already in the sheet are skipped, so running twice adds no rows.
- **OpenAI down or wrong model:** the email is skipped and retried on the next run; nothing is written.
- **Mailbox or Google Sheets down:** one clear error sentence, the run stops cleanly.
- **Broken LLM output:** validated with Pydantic, one retry, then rejected.
- **Invented numbers:** quantities and prices from the LLM must appear in the email text, and the delivery date must not be in the past.
- **Attachments:** `.csv` files are read by Python, never by the LLM.

## Success criteria: results

| Criterion | Target | Result |
|---|---|---|
| Invalid emails get a `rejected` row with a reason | 2 of 2 | ✅ 2/2 (EM-0016 empty body, EM-0017 date as a number) |
| Invalid rows written as `ready` or `needs_review` | 0 | ✅ 0 (row check before every write) |
| Rows added when the same emails run again | 0 | ✅ 0 (duplicates skipped) |
| Correct `check_result` on the test emails | all | ✅ ready, needs_review, not_an_order and rejected as expected (see sheet screenshot) |
| Prices, SKUs and customers only from the reference sheets | 100% | ✅ Python takes them from the sheets, never from the LLM |
| Failure cases with saved evidence | all required | ✅ one log per failure case in `evidence/` |
| Tests | all pass | ✅ 19 passed |

The run time of each run is saved in `evidence/run_*.json` (field `seconds`).

## Evidence

- `evidence/`: final evidence. Test results (19 tests), the final sheet screenshot, a successful run log, and logs of each failure case (`fail_*.txt`, `*_run.json`).
- `evidence/archive/`: older run logs from development (15–16 Dec 2026), kept to show how the pipeline evolved. Not part of the final results.

## Project structure

```
mock_api/      FastAPI mock inbox, synthetic emails and attachments
src/           the pipeline (validation, LLM call, business rules, Sheets client)
tests/         pytest tests, one per failure case
evidence/      run logs and screenshots (archive/ = older development runs)
examples/      sample reference data and LLM response
contracts.md   all system contracts
agents.md      instructions for coding agents
```
