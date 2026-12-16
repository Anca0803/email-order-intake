from datetime import date

from src.business_rules import build_rows
from src.input_validation import validate_email
from src.output_validation import parse_llm_output
from src.reference_data import Customer, Product, ReferenceData

REF = ReferenceData(
    products={"HP-X2": Product.model_validate({
        "sku": "HP-X2", "product_name": "Studio Headphones X2", "standard_price": "129.00",
        "promo_price": "109.00", "promo_start_date": "2026-12-01", "promo_end_date": "2026-12-31"})},
    customers={"northharbour-music.example": Customer.model_validate({
        "customer_id": "C-101", "customer_name": "North Harbour Music",
        "email_domain": "northharbour-music.example", "credit_limit": "10000", "overdue_amount": "0"})},
)
TODAY = date(2026, 12, 15)
ONE_ITEM = '[{"product_mentioned": "X2 headphones", "sku": "HP-X2", "quantity": 10, "customer_unit_price": null}]'


def make_email(sender="orders@northharbour-music.example"):
    email, _ = validate_email({"email_id": "EM-0001", "from": sender, "received_at": "2026-12-15T09:12:00Z",
                               "subject": "Order", "body": "10 X2 headphones by 10 January"})
    return email


def make_output(request_type="order", items=ONE_ITEM):
    output, _ = parse_llm_output(
        '{"request_type": "%s", "items": %s, "requested_delivery_date": "2027-01-10", '
        '"urgency_stated": false, "urgency_reason": null, "other_requests": [], "unclear_points": []}'
        % (request_type, items))
    return output


def test_happy_path_is_ready_with_promo_price():
    [row] = build_rows(make_email(), make_output(), REF, [], TODAY)
    assert row[2] == "C-101"
    assert row[7] == "109.00"      # promo price, not 129.00
    assert row[8] == "1090.00"     # 109.00 x 10
    assert row[10] == 3            # delivery in 26 days
    assert row[11] == "ready"
    assert row[12] == "- promo price"


def test_unknown_sender_needs_review():
    [row] = build_rows(make_email("someone@unknown.example"), make_output(), REF, [], TODAY)
    assert row[11] == "needs_review"
    assert "unknown sender domain" in row[12]


def test_question_is_not_an_order():
    [row] = build_rows(make_email(), make_output("question", "[]"), REF, [], TODAY)
    assert row[11] == "not_an_order"

def test_price_mismatch_needs_review():
    items = ('[{"product_mentioned": "X2 headphones", "sku": "HP-X2", '
             '"quantity": 10, "customer_unit_price": 99.00}]')
    [row] = build_rows(make_email(), make_output(items=items), REF, [], TODAY)
    assert row[11] == "needs_review"
    assert "price mismatch" in row[12]

def test_overdue_customer_needs_review():
    REF.customers["riverside-music.example"] = Customer.model_validate({
        "customer_id": "C-104", "customer_name": "Riverside Music School",
        "email_domain": "riverside-music.example", "credit_limit": "3000", "overdue_amount": "1200"})
    [row] = build_rows(make_email("office@riverside-music.example"), make_output(), REF, [], TODAY)
    assert row[11] == "needs_review"
    assert "overdue amount: 1200.00" in row[12]


def test_credit_limit_exceeded_needs_review():
    items = '[{"product_mentioned": "X2 headphones", "sku": "HP-X2", "quantity": 100, "customer_unit_price": null}]'
    [row] = build_rows(make_email(), make_output(items=items), REF, [], TODAY)
    assert row[11] == "needs_review"
    assert "credit limit exceeded" in row[12]