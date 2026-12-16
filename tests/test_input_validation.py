from src.input_validation import validate_email

GOOD_EMAIL = {
    "email_id": "EM-0016",
    "from": "orders@northharbour.example",
    "received_at": "2026-12-14T09:00:00Z",
    "subject": "Order",
    "body": "Please send 10 HP-X2.",
}


def test_empty_body_is_rejected():
    raw = {**GOOD_EMAIL, "body": "   "}
    email, reason = validate_email(raw)
    assert email is None
    assert "email body is empty" in reason

def test_number_date_is_rejected():
    raw = {**GOOD_EMAIL, "received_at": 20261214}
    email, reason = validate_email(raw)
    assert email is None
    assert "received_at" in reason
