# System contracts: Order Intake

**Use case:** Turn customer order emails into checked order records automatically, so sales admins stop retyping them by hand.

**Fictional company:** NordSound Distribution, a music-gear wholesaler. All data in this project is synthetic.

## Systems

| Role | System | How we connect |
|---|---|---|
| **Source** | Mock inbox API (FastAPI), standing in for the shared sales mailbox | `GET /emails`, `GET /emails/{id}`, `GET /attachments/{id}/{file}` |
| **Reference data 1** | Google Sheet **"Products & prices"** | Google Sheets API, read-only |
| **Reference data 2** | Google Sheet **"Customers"** | Google Sheets API, read-only |
| **LLM** | OpenAI | OpenAI API with JSON output, one call per email; model set in `OPENAI_MODEL` |
| **Destination** | Google Sheet **"Order intake"**, one tab `Orders` | Google Sheets API `values.append`, append only |

The two reference sheets are **never written to**. All results go to the separate "Order intake" sheet.

## 1. System flow and trust boundaries

```
  UNTRUSTED                    ║ CHECK AT THE BOUNDARY          TRUSTED (our code and data)
  ─────────                    ║ ─────────────────────          ───────────────────────────
                               ║
  📧 Email (mock inbox API) ───╫─→ [1] input validation ──┬──→ 🤖 LLM (reads email text only)
                               ║     fields, types,        │            │
                               ║     duplicates            │            ▼
                               ║                           │   [2] LLM output validation
                               ║                           │     JSON, allowed values,
                               ║                           │     no extra fields
                               ║                           │            │
  📎 Excel / CSV attachment ───╫─→ [3] file validation ────┘            │
                               ║     type, size, columns                │
                               ║                                        ▼
  📊 Products & prices sheet ──╫─→ [4] reference validation ──→ 🐍 business rules
  📊 Customers sheet ──────────╫─→     format of each row             price, credit, customer…
                               ║                                        │
                               ║                                        ▼
                               ║                               [5] output validation
                               ║                                 row matches contract
                               ║                                        │
                               ║                                        ▼
                               ║                               📊 "Order intake" sheet (append only)
                               ║                                 one tab: Orders
```

The LLM sits **inside** the pipeline but its answer is treated as untrusted: it must pass check [2] before Python uses it.

| Data | Trust level | Why |
|---|---|---|
| Email content and attachments | Untrusted | Written by customers; can be messy, wrong or manipulative. Excel files are read by Python, never by the LLM. |
| LLM output | Untrusted | Can be malformed, incomplete or invented |
| Products & prices sheet, Customers sheet | Trusted source of truth, but still checked for format | Maintained by the company; a broken row must not crash or mislead the pipeline |

## 2. Input contract

**Source system:** Mock inbox API (FastAPI), standing in for a shared sales mailbox.

**Request:** `GET http://127.0.0.1:8000/emails` returns a JSON array of email objects. `GET /emails/{email_id}` returns one email (used for the email link).

### Fields

| Field | Required | Type | Rule |
|---|---|---|---|
| `email_id` | yes | string | Pattern `EM-` + 4 digits, e.g. `EM-0001`. Unique per email. |
| `from` | yes | string | Must look like an email address |
| `received_at` | yes | string | ISO 8601 with time zone, e.g. `2026-12-15T09:12:00Z`. Numbers are rejected. |
| `subject` | yes | string | May be empty (`""`) |
| `body` | yes | string | Must not be empty after trimming spaces |
| `attachments` | no | list | Each item has `filename` (string) and `url` (string). See section 3. |

Unknown extra fields are ignored.

### Example: valid input

```json
{
  "email_id": "EM-0001",
  "from": "orders@northharbour-music.example",
  "received_at": "2026-12-15T09:12:00Z",
  "subject": "Order for January",
  "body": "Hi, please send us 10 Studio Headphones X2 and 4 audio interfaces (the 2-channel one). We need them by 10 January. Thanks, Lena"
}
```

### Examples: invalid input

```json
{ "email_id": "EM-0016", "from": "orders@soundworks-studios.example",
  "received_at": "2026-12-15T10:00:00Z", "subject": "Order", "body": "   " }
```
Rejected: `body` is empty.

```json
{ "email_id": "EM-0017", "from": "info@elbe-audio.example",
  "received_at": 1797328320, "subject": "Order", "body": "5 XLR cables please" }
```
Rejected: `received_at` is a number, not an ISO 8601 string.

### Example: valid input with an Excel attachment

```json
{
  "email_id": "EM-0021",
  "from": "orders@northharbour-music.example",
  "received_at": "2026-12-15T11:40:00Z",
  "subject": "January order",
  "body": "Hello, please find our order attached. Could you also send us the last invoice? Best regards, Lena",
  "attachments": [
    { "filename": "order_january.xlsx",
      "url": "http://127.0.0.1:8000/attachments/EM-0021/order_january.xlsx" }
  ]
}
```

## 3. Attachment contract (customer order files)

Some customers send their order as an Excel file instead of writing it in the email. **Python reads the file. The LLM never reads attachment contents.**

**Download:** `GET http://127.0.0.1:8000/attachments/{email_id}/{filename}`

| Rule | Value |
|---|---|
| Accepted types | `.xlsx`, `.csv` (UTF-8, `;` or `,` separator) |
| Maximum size | 1 MB |
| Order files per email | 1 (if there are more, only the first accepted file is read and the order goes to review) |
| Sheet read | The first worksheet; the first row holds the column names |

### Expected columns

Customers use their own column names, so Python matches them against a fixed list (upper/lower case and extra spaces are ignored):

| Field | Required | Accepted column names | Rule |
|---|---|---|---|
| `sku` | one of `sku` **or** `product_name` | `sku`, `article no`, `item no` | Must match a `sku` in the Products & prices sheet |
| `product_name` | one of `sku` **or** `product_name` | `product name`, `product`, `description` | Used only when the row has no SKU. Must match a `product_name` exactly (upper/lower case and extra spaces ignored). |
| `quantity` | yes | `quantity`, `qty` | Whole number > 0 |
| `unit_price` | no | `unit price`, `price`, `net price` | Number with a dot as decimal separator, e.g. `129.00` |
| `requested_by` | no | `delivery date` | A date cell or text in `YYYY-MM-DD` |

Other columns are ignored. Empty rows are skipped.

**Why exact matching here, and not the LLM?** A file is already structured, so Python reads it reliably and quickly. If a row has neither a known SKU nor an exact product name, the line goes to `needs_review` with `attachment row <n>: product not identified`. Fuzzy matching of file rows is out of scope.

### Example file

| Item no | Description | Qty | Net price | Delivery date |
|---|---|---|---|---|
| HP-X2 | Studio Headphones X2 | 10 | 109.00 | 2027-01-10 |
| AI-2CH | Audio Interface 2-Channel | 4 | 159.00 | 2027-01-10 |

### When an email has a readable order file

- **Items come from the file only.** Items the LLM finds in the email text are ignored, so nothing is counted twice.
- The LLM still reads the email text for `request_type`, `other_requests`, `unclear_points` and a delivery date.
- A `requested_by` in the file wins over one in the email text.

## 4. Reference data contract (two Google Sheets, read-only)

### Products & prices sheet

One row per product. All prices are **net, in EUR**.

| Column | Required | Type | Rule |
|---|---|---|---|
| `sku` | yes | string | Unique, e.g. `HP-X2` |
| `product_name` | yes | string | Not empty |
| `standard_price` | yes | number | > 0, dot as decimal separator, e.g. `129.00` |
| `promo_price` | no | number or `n/a` | `n/a`, `N/A` or an empty cell mean "no promo" |
| `promo_start_date` | only with a promo | date | `YYYY-MM-DD` |
| `promo_end_date` | only with a promo | date | Not before `promo_start_date` |

```
| sku    | product_name              | standard_price | promo_price | promo_start_date | promo_end_date |
| HP-X2  | Studio Headphones X2      | 129.00         | 109.00      | 2026-12-01       | 2026-12-31     |
| AI-2CH | Audio Interface 2-Channel | 179.00         | n/a         |                  |                |
| MIC-C1 | Condenser Microphone C1   | 149.00         | 129.00      | 2027-01-15       | 2027-02-15     |
```

#### Which price applies (per order line)

The **email date** (`received_at`, the day the email arrived) decides. Start and end dates are both included.

```
promo_price is n/a or empty?                         → standard_price
promo_start_date ≤ email date ≤ promo_end_date?  yes → promo_price
                                                 no  → standard_price
```

| SKU | Email arrives | Price used | Why |
|---|---|---|---|
| HP-X2 | 15 Dec 2026 | 109.00 (promo) | Inside the promo period |
| HP-X2 | 31 Dec 2026 | 109.00 (promo) | The last day still counts |
| HP-X2 | 2 Jan 2027 | 129.00 (standard) | The promo has ended |
| AI-2CH | any day | 179.00 (standard) | No promo |
| MIC-C1 | 15 Dec 2026 | 149.00 (standard) | The promo hasn't started yet |

#### Problems in a price row

| Problem | What happens |
|---|---|
| Promo price filled, but a promo date is missing or unreadable | Standard price is used; warning in the run log |
| `promo_end_date` before `promo_start_date` | Standard price is used; warning in the run log |
| Promo price higher than or equal to the standard price | Standard price is used; warning in the run log |
| `standard_price` missing or not a number | The SKU has no valid price → `no valid price` → `needs_review` |

### Customers sheet

| Column | Required | Type | Rule |
|---|---|---|---|
| `customer_id` | yes | string | Unique, e.g. `C-101` |
| `customer_name` | yes | string | Not empty |
| `email_domain` | yes | string | Unique, e.g. `northharbour-music.example`. Used to recognize the sender. |
| `credit_limit` | yes | number | > 0, EUR |
| `overdue_amount` | yes | number | EUR; can be **positive, zero or negative** |

**Meaning of `overdue_amount`:**

| Value | Meaning | Effect |
|---|---|---|
| > 0 | The customer owes money that is past due | Order goes to `needs_review` |
| 0 | Nothing overdue | OK |
| < 0 | The customer has a credit (for example an overpayment) | OK |

### General rules

- A reference row that breaks these rules is skipped and logged.
- If a whole sheet can't be read, **no order can be `ready`** (see sections 6 and 8).

## 5. LLM contract

**Task:** Read one email and turn the customer's language into structured order data. This is the only LLM transformation in the project.

**Context the LLM receives (and nothing else):**
- email `subject` and `body`
- the date the email was received (to resolve dates like "next Friday")
- the list of products: `sku` and `product_name` only
- the names of any attachments, with a note that their items are read separately

**The LLM does not receive:** the sender address, attachment contents, customer data, our prices or promos, overdue amounts or credit limits.

### Required output (JSON only, no extra text)

```json
{
  "request_type": "order",
  "items": [
    {
      "product_mentioned": "Studio Headphones X2",
      "sku": "HP-X2",
      "quantity": 10,
      "customer_unit_price": null
    }
  ],
  "requested_delivery_date": "2027-01-10",
  "urgency_stated": false,
  "urgency_reason": null,
  "other_requests": [],
  "unclear_points": []
}
```

| Field | Type | Allowed values |
|---|---|---|
| `request_type` | string | `order`, `change`, `complaint`, `question`, `thanks`, `spam`, `other` |
| `items` | list | Empty list if the email contains no products |
| `items[].product_mentioned` | string | The customer's own words for the product |
| `items[].sku` | string or `null` | A SKU from the product list in the prompt. The LLM **matches the customer's wording to a `product_name`**, even when no SKU is written (see "Matching products to SKUs"). `null` if no product clearly matches. |
| `items[].quantity` | integer > 0 or `null` | `null` if the customer gives no clear number |
| `items[].customer_unit_price` | number or `null` | Only a price the customer actually wrote; `null` otherwise |
| `requested_delivery_date` | `YYYY-MM-DD` or `null` | `null` if no clear date is given |
| `urgency_stated` | boolean | `true` only if the customer clearly says it is urgent or explains a time-critical reason ("ASAP", "urgent", "our shop opens Monday") |
| `urgency_reason` | string or `null` | A short English phrase with the reason, e.g. "store opening on Monday"; `null` if `urgency_stated` is `false` |
| `other_requests` | list of strings | Short English phrases for non-order requests, e.g. "send the previous invoice". No small talk. |
| `unclear_points` | list of strings | Anything ambiguous, e.g. "quantity for cables not stated" |

Any field not listed above (for example `price`, `total`, `customer_id`) makes the output invalid.

### Matching products to SKUs

Customers rarely write SKUs. Matching their words to a product is one of the LLM's main jobs.

| Customer writes | LLM returns | Why |
|---|---|---|
| "10 × HP-X2" | `HP-X2` | SKU written directly |
| "10 Studio Headphones X2" | `HP-X2` | Matches `product_name` |
| "ten of the X2 headphones" | `HP-X2` | Clear partial match, number in words |
| "4 Audio Interfaces, the 2-channel one" | `AI-2CH` | Description matches one product |
| "5 C1 condenser mics" | `MIC-C1` | Abbreviated name, same product |
| "some headphones" (we sell X1 and X2) | `null` + unclear point "which headphones: X1 or X2?" | More than one product fits |
| "3 purple guitar straps" | `null` + unclear point "product not in catalog" | No product fits |

**Rules for the LLM:**
- Return a `sku` only when **exactly one** product clearly matches.
- Always fill `product_mentioned` with the customer's own words, so a person can check the match.
- Never return a SKU that isn't in the list.

**Python checks the match:** every returned `sku` must exist in the Products & prices sheet (rule 4). The run log keeps `product_mentioned` for every line, and when no product matches, `notes` shows the customer's own words.

### The LLM must not invent

- a SKU that isn't in the product list
- a quantity, date or price the customer didn't write
- urgency the customer didn't express (polite phrases like "at your earliest convenience" are not urgent)
- the customer's identity
- our prices, totals or discounts

### When the email lacks information

Use `null` for the missing value and add a short explanation to `unclear_points`. Never guess.

## 6. Business rules (deterministic Python)

The LLM output (and the items from an order file, if there is one) is combined with the reference data. An order is **`ready`** only if all of these are true. Otherwise it is **`needs_review`** and every failed rule is written to `notes`.

| # | Rule | Review reason if it fails |
|---|---|---|
| 1 | Sender's email domain matches a customer's `email_domain` | `unknown sender domain` |
| 2 | `request_type` is `order` | `request type '<type>' needs a person` |
| 3 | At least one item | `no items found` |
| 4 | Every `sku` exists in the Products & prices sheet | `item <n>: product not identified` |
| 5 | Every item has a quantity | `item <n>: quantity missing` |
| 6 | Every SKU has a valid price (promo or standard, see section 4) | `item <n>: no valid price` |
| 7 | Customer price is empty or equals the price that applies (±0.01 €) | `item <n>: price mismatch, customer X €, price list Y € (promo/standard)` |
| 8 | Delivery date is empty or not before the received date | `delivery date in the past` |
| 9 | Both reference sheets could be read | `reference data unavailable` |
| 10 | `overdue_amount` ≤ 0 | `customer has overdue amount: X €` |
| 11 | `overdue_amount` + this order total ≤ `credit_limit` | `credit limit exceeded: X € + Y € > Z €` |
| 12 | `unclear_points` is empty | `LLM flagged: <point>` |
| 13 | Any attachment is an accepted type and could be read | `attachment type not supported` / `attachment could not be read` |
| 14 | An order file has the required columns and valid values in every row | `attachment: column 'quantity' not found` / `attachment row <n>: quantity not a number` |

### Where the customer's price is compared (rule 7)

The comparison happens in **Python**, in `business_rules.py`, after the price has been looked up in `pricing.py`:

```
customer's price ──┐   from the LLM (customer_unit_price) or the order file (unit price column)
                   ├──→ rule 7: difference > 0.01 €? ──yes──→ check_result = needs_review
price ─────────────┘   from the Products & prices sheet          notes: "price mismatch: customer 159.00, price list 179.00"
                       (promo or standard on the email date)
                                                    └──no───→ OK, nothing added
```

- If the customer wrote **no price**, there is nothing to compare and the rule passes.
- The Orders tab always shows **our** `price`. The customer's price appears only in `notes` when it differs, and is always kept in the run log.

### How the customer is linked

```
sender email ──→ email_domain ──→ customer_id ──→ customer_name, credit_limit, overdue_amount
                 (Customers sheet)    │
                                      └──→ written to the Orders tab
```

The email domain is used **only once**, to find the `customer_id`. Every later step (overdue check, credit check, the Orders tab) uses `customer_id`, never the customer name.

**Order total** = sum of all lines, each line = price that applies × quantity. It is never calculated from the customer's price.

**Credit example:** credit limit 5,000 €, `overdue_amount` −300 € (credit), order 4,800 € → −300 + 4,800 = 4,500 € ≤ 5,000 € → OK.

`other_requests` never blocks an order. They are written to `notes` as "also asks: …".

Emails with `request_type` = `question`, `thanks`, `spam` or `other` and no items create **no order**. They get one row with `check_result` = `not_an_order`.

### Priority

The LLM only reports whether the customer **expressed** urgency. Python sets the priority number with fixed rules, so a customer who writes "URGENT" on every email can't jump the queue on words alone.

| Priority | Rule |
|---|---|
| 1 urgent | `request_type` is `complaint`, **or** delivery requested within 3 days |
| 2 high | `urgency_stated` is `true`, **or** the order is `needs_review`, **or** delivery within 7 days |
| 3 normal | delivery within 30 days |
| 4 low | delivery later than 30 days, or no date given |

The first rule that matches wins. Days are counted from the day the email is processed. Priority is written once and does not change by itself later.

The team works with a filter view sorted by **priority (1 first), then `received_at` (oldest first)**, hiding rows whose `order_status` is `order_sent` or `cancelled`.

## 7. Output contract

**Destination system:** Google Sheets, a separate spreadsheet "Order intake" (not one of the two reference sheets), with **one tab called `Orders`**.

**Request method:** Google Sheets API `spreadsheets.values.append`. The pipeline only **appends** rows and never updates or deletes them.

### One tab, one row per order line

Every processed email produces at least one row, and the `check_result` column says what the system's checks found:

| `check_result` | Meaning | Rows |
|---|---|---|
| `ready` | Order passed every check | One row per order line |
| `needs_review` | Order with at least one problem | One row per order line, or one row if there are no items |
| `not_an_order` | Question, thanks, spam or other | One row |
| `rejected` | Invalid email or invalid LLM answer | One row |

Duplicates produce **no row** (only a line in the run log).

### Columns (15)

| # | Column | Type | Content |
|---|---|---|---|
| 1 | `email_id` | string | From input; also used for the duplicate check |
| 2 | `received_at` | datetime | From input, `YYYY-MM-DD HH:MM` |
| 3 | `customer_id` | string or empty | From the Customers sheet, e.g. `C-101`; empty if unknown. **The key that links an order to the customer's finance data.** |
| 4 | `customer` | string or empty | `customer_name` from the Customers sheet, for people to read; empty if unknown |
| 5 | `sku` | string or empty | e.g. `HP-X2`; must exist in the Products & prices sheet. **The key that links an order line to the product and its price.** Empty if no product was identified. |
| 6 | `product_name` | string or empty | From the Products & prices sheet, for people to read |
| 7 | `quantity` | integer or empty | From LLM or order file |
| 8 | `price` | number or empty | Unit price from **our** price list that applies on the email date: promo or standard (section 4). Never the customer's price. |
| 9 | `line_total` | number or empty | `price × quantity` |
| 10 | `requested_by` | date or empty | Latest date the customer asked for, not a confirmed delivery date. `YYYY-MM-DD`, from LLM or order file. In code: `requested_delivery_date`. |
| 11 | `priority` | integer 1–4 or empty | Python, rules above; empty for `rejected` |
| 12 | `check_result` | string | `ready`, `needs_review`, `not_an_order`, `rejected` |
| 13 | `notes` | string | Everything a person needs to read, one per line, each starting with `- ` (see below) |
| 14 | `order_status` | string | Pipeline writes `new` on order rows (empty otherwise); team edits: `new`, `under_review`, `order_sent`, `cancelled` |
| 15 | `email_url` | link | `http://127.0.0.1:8000/emails/<email_id>` |

### `check_result` vs `order_status`

| | `check_result` | `order_status` |
|---|---|---|
| Question it answers | What did the system's checks find? | Where is the order in our process? |
| Set by | The pipeline, once, when the email is processed | The sales team, by hand |
| Changes later? | Never | Yes: `new` → `under_review` → `order_sent` (or `cancelled`) |

Because `check_result` never changes, the share of `ready` rows shows the automation rate.

### What goes into `notes`

| Situation | Example text |
|---|---|
| Promo price used | `promo price` |
| Any failed business rule | `customer has overdue amount: 2450.00 €`, `credit limit exceeded: 4500.00 € + 900.00 € > 5000.00 €` |
| Price mismatch | `price mismatch: customer 159.00, price list 179.00` |
| Product not matched | `product not identified: "purple guitar straps"` |
| Urgency stated by the customer | `customer says urgent: store opening on Monday` |
| Other requests | `also asks: send the last invoice` |
| Not an order | `question: is the 4-channel interface in stock?` |
| Rejected | `rejected at input: email body is empty` |

### Example rows

| email_id | customer_id | customer | sku | product_name | quantity | price | line_total | priority | check_result | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| EM-0001 | C-101 | North Harbour Music | HP-X2 | Studio Headphones X2 | 10 | 109.00 | 1090.00 | 3 | ready | promo price |
| EM-0021 | C-101 | North Harbour Music | AI-2CH | Audio Interface 2-Channel | 4 | 179.00 | 716.00 | 2 | needs_review | - price mismatch: customer 159.00, price list 179.00<br>- also asks: send the last invoice |
| EM-0009 | C-103 | Elbe Audio | | | | | | 4 | not_an_order | question: is the 4-channel interface in stock? |
| EM-0016 | | | | | | | | | rejected | rejected at input: email body is empty |

### Example: row that output validation refuses

```json
{ "email_id": "EM-0005", "customer_id": "", "check_result": "ready" }
```
Refused: a `ready` row must have a `customer_id`, a `sku`, a quantity and a price.

### Traceability

Every row links back to its source through `email_id` and `email_url`. The run log (`output/run_<timestamp>.json`) also records, per email, the processing time, the raw LLM answer and the customer's stated prices.

## 8. Failure handling

| Case | Example | What happens | Sent to destination? |
|---|---|---|---|
| Missing required input field | `body` empty | One row with `check_result` = `rejected`, notes `rejected at input: …` | Yes, as `rejected` |
| Invalid input type | `received_at` is a number | One row with `check_result` = `rejected`, notes `rejected at input: …` | Yes, as `rejected` |
| LLM call fails | timeout, 500, wrong API key | Nothing written; logged in the run log, and the email is tried again on the next run | No |
| LLM output is not valid JSON | plain text answer | Retry once, then one row with `check_result` = `rejected`, notes `rejected at LLM output: …` | Yes, as `rejected` |
| LLM output misses a field or has an extra one | no `request_type`, or a `price` field | Retry once, then one row with `check_result` = `rejected` | Yes, as `rejected` |
| Duplicate source record | `EM-0001` arrives again | Skipped and logged; nothing written | No |
| Destination API fails | Google Sheets returns 500 or times out | Retry 3 times, then save to `output/failed_outbox.json` | No (saved locally) |
| Reference sheet unreadable | Customers sheet not shared, or a column renamed | Orders still recorded, but all `needs_review`: `reference data unavailable` | Yes, never as `ready` |
| Attachment wrong type | `order.pdf` | Order recorded as `needs_review`: `attachment type not supported` | Yes, never as `ready` |
| Attachment corrupt or can't be downloaded | broken `.xlsx`, 404 | Order recorded as `needs_review`: `attachment could not be read` | Yes, never as `ready` |
| Attachment missing a required column or has a bad value | no `Qty` column; `Qty` = "ten" | Order recorded as `needs_review` with the column or row named | Yes, never as `ready` |

No invalid order is ever written as `ready` or `needs_review`. Invalid emails only appear as `rejected` rows with the reason.

## 9. Success criteria

Measured on a fixed test set of **20 synthetic emails**: 12 free-text orders, 4 with Excel/CSV attachments, 2 non-order messages and 2 invalid emails, plus 1 repeated email for the duplicate test. Each email has an expected result in `examples/expected_results.json`.

| # | Criterion | Target | How we measure it |
|---|---|---|---|
| 1 | Invalid emails get a `rejected` row with a reason | 100% (2 of 2) | Compare the Orders tab with expected results |
| 2 | Invalid records written as `ready` or `needs_review` | 0 | Output validation tests + check of the Orders tab |
| 3 | Rows added when the same emails are processed again | 0 | Run the pipeline twice; row count must not change |
| 4 | Correct SKU and quantity on free-text order lines, including lines where only the product name was written | ≥ 90% | Compare Orders tab with expected results |
| 4b | Wrong SKU returned where the product was ambiguous or unknown | 0 (must be `null`) | Ambiguous and unknown products in the test set |
| 5 | Correct `check_result` (`ready` / `needs_review` / `not_an_order` / `rejected`) | 100% (20 of 20) | Compare with expected results |
| 6 | Lines from valid order files in Orders | 100% | Compare with the lines in each test file |
| 7 | Prices, SKUs or customers not from the reference sheets | 0 | Test checks every row against the reference data |
| 7b | Correct price (promo or standard) on every priced line | 100% | Compare `price` with expected results, including promo start/end days |
| 8 | Required failure cases with saved evidence | 6 of 6 | Files in `evidence/` |
| 9 | Run time for 20 emails | < 2 minutes | Timer in the run log |
| 10 | Setup from a clean environment | ≤ 15 minutes with README only | Fresh clone, follow README |

## 10. Scope limits

| In scope | Out of scope |
|---|---|
| One source system (mock inbox API) and one destination (Google Sheets) | Real mailbox (Outlook, Gmail) |
| One LLM transformation: understanding the email text | Translation, summaries or any second LLM task |
| `.xlsx` and `.csv` attachments, read by Python | PDF attachments |
| Appending new rows | Updating or deleting rows |
| Synthetic data for one fictional company | Real customer data, several companies |
| Emails, order files and reference data in English, with `.` as decimal separator and `YYYY-MM-DD` dates | Other languages and local number or date formats |
| Command-line run | Web front end, scheduling, notifications |
| Direct LLM call | Agents, tool calling, MCP, RAG |

**Order of work:** the core path (email → LLM → checks → Orders tab, with all failure cases) must work before any extra is added.
