"""Reads .csv order attachments with Python. The LLM never reads attachments (contracts.md)."""
import csv
import io

import requests

from src.output_validation import LLMItem


class AttachmentError(Exception):
    """An attachment could not be downloaded or read."""


def parse_csv_items(text: str) -> list[LLMItem]:
    """Turn CSV text (columns sku, quantity) into order items."""
    try:
        return [
            LLMItem(product_mentioned=f"{row['sku'].strip()} (from attachment)",
                    sku=row["sku"].strip().upper(),
                    quantity=int(row["quantity"]),
                    customer_unit_price=None)
            for row in csv.DictReader(io.StringIO(text))
        ]
    except (KeyError, ValueError) as error:
        raise AttachmentError(f"attachment unreadable: {error}") from error


def read_csv_items(url: str, timeout: float = 10) -> list[LLMItem]:
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as error:
        raise AttachmentError(f"attachment not reachable: {error}") from error
    return parse_csv_items(response.text)