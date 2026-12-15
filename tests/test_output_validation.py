from datetime import date

from src.output_validation import check_grounding, parse_llm_output

from src.output_validation import validate_rowgit add .
git commit -m "Day 3: Orders row validation"
git push

GOOD = ('{"request_type": "order", "items": [{"product_mentioned": "X2 headphones", '
        '"sku": "HP-X2", "quantity": 10, "customer_unit_price": null}], '
        '"requested_delivery_date": "2027-01-10", "urgency_stated": false, '
        '"urgency_reason": null, "other_requests": [], "unclear_points": []}')


def test_valid_output_passes():
    output, reason = parse_llm_output(GOOD)
    assert reason is None
    assert output.items[0].sku == "HP-X2"


def test_not_json_is_rejected():
    output, reason = parse_llm_output("Sure! The customer wants 10 headphones.")
    assert output is None
    assert "not valid JSON" in reason


def test_missing_field_is_rejected():
    output, reason = parse_llm_output(GOOD.replace('"request_type": "order", ', ""))
    assert output is None
    assert "request_type" in reason


def test_extra_field_is_rejected():
    output, reason = parse_llm_output(GOOD.replace('"items"', '"price": 99, "items"'))
    assert output is None
    assert "price" in reason


def test_invented_quantity_is_flagged():
    output, _ = parse_llm_output(GOOD)
    problems = check_grounding(output, "Please send some X2 headphones", date(2026, 12, 15))
    assert problems == ["item 1: quantity 10 not found in email"]


def test_quantity_in_words_is_accepted():
    output, _ = parse_llm_output(GOOD)
    assert check_grounding(output, "Please send ten X2 headphones", date(2026, 12, 15)) == []


def test_delivery_date_in_past_is_flagged():
    output, _ = parse_llm_output(GOOD)
    problems = check_grounding(output, "10 X2 headphones", date(2027, 2, 1))
    assert "delivery date in the past" in problems




GOOD_ROW = ["EM-0001", "2026-12-15 09:12", "C-101", "North Harbour Music", "HP-X2",
            "Studio Headphones X2", 10, "109.00", "1090.00", "2027-01-10", 3, "ready",
            "promo price", "new", "http://127.0.0.1:8000/emails/EM-0001"]


def test_good_row_is_accepted():
    assert validate_row(GOOD_ROW) is None


def test_ready_row_without_customer_is_refused():
    row = GOOD_ROW.copy()
    row[2] = ""  # no customer_id: the example in contracts.md section 7
    assert "ready row must have" in validate_row(row)