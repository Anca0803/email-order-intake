import pytest

from src.attachments import AttachmentError, parse_csv_items


def test_csv_rows_become_items():
    items = parse_csv_items("sku,quantity\nHP-X2,6\nai-2ch,2\n")
    assert [(item.sku, item.quantity) for item in items] == [("HP-X2", 6), ("AI-2CH", 2)]


def test_bad_csv_is_refused():
    with pytest.raises(AttachmentError):
        parse_csv_items("sku,quantity\nHP-X2,six\n")