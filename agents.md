# agents.md: instructions for coding agents

Read this file and `contracts.md` before you change anything in this repository.

## 1. Project purpose

Order Intake turns customer order emails into checked order records. It reads emails from a mock inbox API, uses one LLM call to understand the email text, checks the result with deterministic Python rules against company data in Google Sheets, and appends validated rows to a Google Sheet.

This is a **direct LLM integration**, not an agent. The application must never let the LLM call tools, choose actions or write to any system.

## 2. Active scope

Build only what is listed here. Ask before adding anything else.

- Mock inbox API (FastAPI) serving synthetic emails and attachments
- Input validation with Pydantic
- Duplicate check on `email_id`
- One OpenAI call per email (JSON output), returning JSON as defined in `contracts.md` section 5. Model name comes from `OPENAI_MODEL`, never hard-coded.
- LLM output validation with Pydantic, with one retry
- Reading `.xlsx` and `.csv` attachments with Python (no LLM)
- Business rules in `contracts.md` section 6, including the promo/standard price rule (section 4), overdue check and credit limit
- Reading the two reference sheets ("Products & prices", "Customers") read-only, and appending results to the separate "Order intake" sheet through the Google Sheets API
- One output tab `Orders` with the 15 columns in `contracts.md` section 7; `rejected` and `not_an_order` rows go in the same tab
- Local outbox on destination failure, and a run log per run
- Tests for every failure case in `contracts.md` section 8

## 3. System contracts

`contracts.md` is the single source of truth. Follow it exactly.

- Do not add, rename or remove fields in any contract without asking.
- If code and `contracts.md` disagree, `contracts.md` wins. Point out the conflict instead of guessing.

### Who decides what

| The LLM may | The LLM must never |
|---|---|
| Classify the request type | Decide prices, totals or discounts |
| Extract items, quantities, dates and the customer's stated price | Decide which customer sent the email |
| Match the customer's product wording to a SKU **from the list it is given** (even when no SKU is written), or return `null` if not exactly one product fits | Read attachment contents |
| Report stated urgency and other requests | Decide `check_result` or priority |
| List unclear points | Write to Google Sheets or call any tool |

Everything in the right column is done by Python.

## 4. Repository map

```
order-intake/
├── README.md               setup, run instructions, file map
├── agents.md               this file
├── contracts.md            all system contracts
├── mock_api/
│   ├── app.py              FastAPI mock inbox
│   └── data/               emails.json, attachments/
├── src/
│   ├── config.py           reads environment variables
│   ├── fetch_emails.py     calls the mock inbox API
│   ├── input_validation.py Pydantic model for emails
│   ├── attachments.py      reads .xlsx / .csv order files
│   ├── llm_extract.py      prompt and LLM call
│   ├── output_validation.py Pydantic models for LLM output and output rows
│   ├── reference_data.py   reads and validates the two reference sheets
│   ├── pricing.py          promo or standard price for a SKU on a date
│   ├── business_rules.py   all 14 rules, price and credit checks
│   ├── sheets_client.py    Google Sheets read and append, retries
│   └── integration.py      runs the pipeline end to end
├── examples/               valid/invalid input, LLM response, output rows
├── evidence/               run logs and screenshots of real runs
├── tests/                  pytest tests, one per failure case
├── requirements.txt
└── .env.example
```

## 5. Commands

```bash
# install (Windows, Git Bash)
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt

# start the mock inbox (terminal 1)
python -m uvicorn mock_api.app:app

# run the pipeline (terminal 2)
python -m src.integration

# run without writing to Google Sheets (local mock sheet: output/mock_orders.json)
python -m src.integration --destination mock

# tests
python -m pytest -v
```

## 6. Definition of done

A task is done only when all of these are true:

- The code follows `contracts.md`.
- `python -m pytest` passes.
- No invalid record can be written as `ready` or `needs_review`.
- New behaviour has a test, including at least one failure case.
- README and `examples/` are updated if the behaviour changed.
- No secrets are in the code, logs or commits.

## 7. Rules for secrets

- All keys live in `.env`, which is listed in `.gitignore`. Never commit it.
- Required variables: `OPENAI_API_KEY`, `OPENAI_MODEL`, `GOOGLE_SERVICE_ACCOUNT_FILE`, `PRODUCTS_SHEET_ID`, `CUSTOMERS_SHEET_ID`, `OUTPUT_SHEET_ID`, `MAILBOX_API_URL`.
- The service account has **Viewer** access to the two reference sheets and **Editor** access only to the output sheet.
- `.env.example` lists variable **names** only, never values.
- The Google service account key file stays outside the repository; its path goes in `.env`.
- Never print keys, tokens or full request headers in logs or error messages.
- Use only synthetic data. Customer names and email addresses use the `.example` domain.
- All test data is in English: emails, order files, column names and reference sheets. Do not add support for other languages or local number formats.

## 8. Rules for changing files

- Make small changes and explain what changed and why.
- Do not change `contracts.md` or this file unless you are asked to.
- Do not rename files or folders in the repository map without asking.
- Do not delete tests. If a test is wrong, explain why before changing it.
- Write all code, comments and docs in English.
- Prefer the standard library and the packages in `requirements.txt`. Ask before adding a new dependency.
- Use the official `openai` Python package for LLM calls. Do not add other LLM providers.
- Keep functions small and typed. Business rules must be pure functions so they can be tested without APIs.
- Pass the email date into pricing explicitly. Never use today's date to pick a promo or standard price.
- Use `Decimal` for money, and round to 2 decimals only when writing output.
- Link customer data only by `customer_id`. The email domain is used once to find the `customer_id`; never match customers by name.

## 9. Out of scope

Do not build any of these, even if it seems helpful:

- Agents, tool calling, MCP or RAG
- A second LLM transformation (for example translation)
- Reading PDF attachments
- Connecting to a real mailbox (Outlook, Gmail)
- Sending emails or replies to customers
- A web front end or dashboard (a Streamlit page is a possible later extra, only if asked)
- Updating or deleting rows in the Google Sheet
- Extra output tabs or extra columns beyond the 15 in `contracts.md`
- Writing anything to the "Products & prices" or "Customers" sheets
- Customer-specific prices, discounts or invoice-level credit checks
- Multi-user, multi-tenant or login features
- Any extra system not listed in `contracts.md`

## 10. Lessons learned during the build

- Model: `OPENAI_MODEL=gpt-6-luna` (gpt-5-nano was shut down).
- Git Bash on Windows cannot run the `.venv/Scripts/*.exe` shims. Always use `python -m pip`, `python -m uvicorn`, `python -m pytest`.
- Field names: the LLM and code use `requested_delivery_date`; the sheet column is `requested_by`.
- Prompt rules added after the first real run:
  - A question with no order returns `items: []`.
  - A delivery deadline is not urgency.
  - A missing price or date is not an unclear point.
  - Questions go in `other_requests`.
- Every external failure (mailbox, OpenAI, Google Sheets) must print one clear sentence and write nothing wrong.
