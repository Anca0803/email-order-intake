"""LLM output contract (contracts.md section 5): nothing from the LLM is used before this check."""
import json
import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

RequestType = Literal["order", "change", "complaint", "question", "thanks", "spam", "other"]
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "twenty": 20}


class LLMItem(BaseModel):
    model_config = ConfigDict(extra="forbid")  # any extra field makes the output invalid

    product_mentioned: str
    sku: str | None
    quantity: int | None = Field(gt=0)
    customer_unit_price: Decimal | None


class LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_type: RequestType
    items: list[LLMItem]
    requested_delivery_date: date | None
    urgency_stated: bool
    urgency_reason: str | None
    other_requests: list[str]
    unclear_points: list[str]


def parse_llm_output(raw: str) -> tuple[LLMOutput | None, str | None]:
    """Return (output, None) if valid, or (None, reason) if rejected."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None, "rejected at LLM output: not valid JSON"
    try:
        return LLMOutput.model_validate(data), None
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"]) or "output"
        return None, f"rejected at LLM output: {field}: {first['msg']}"


def _numbers_in(text: str) -> set[Decimal]:
    """All numbers written in the email, as digits or as simple words."""
    found = {Decimal(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    lower = text.lower()
    found |= {Decimal(v) for word, v in NUMBER_WORDS.items() if re.search(rf"\b{word}\b", lower)}
    return found


def check_grounding(output: LLMOutput, body: str, received: date) -> list[str]:
    """Teacher's tip: numbers must really appear in the email; the date must not be in the past."""
    numbers = _numbers_in(body)
    problems = []
    for n, item in enumerate(output.items, start=1):
        if item.quantity is not None and Decimal(item.quantity) not in numbers:
            problems.append(f"item {n}: quantity {item.quantity} not found in email")
        if item.customer_unit_price is not None and item.customer_unit_price not in numbers:
            problems.append(f"item {n}: price {item.customer_unit_price} not found in email")
    if output.requested_delivery_date and output.requested_delivery_date < received:
        problems.append("delivery date in the past")
    return problems

CHECK_RESULTS = {"ready", "needs_review", "not_an_order", "rejected"}


def validate_row(row: list) -> str | None:
    """Output contract (section 7). Returns a reason if the row must NOT be sent, else None."""
    if len(row) != 15:
        return f"row has {len(row)} columns, expected 15"
    if not re.fullmatch(r"EM-\d{4}", str(row[0])):
        return "email_id missing or wrong format"
    if row[11] not in CHECK_RESULTS:
        return f"unknown check_result '{row[11]}'"
    if row[10] != "" and row[10] not in {1, 2, 3, 4}:
        return "priority must be 1 to 4"
    if row[11] == "ready" and (not row[2] or not row[4] or row[6] == "" or not row[7]):
        return "a ready row must have a customer_id, a sku, a quantity and a price"
    return None