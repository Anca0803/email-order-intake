"""Reference data contract (contracts.md section 4): reads and checks the two read-only sheets."""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.config import require
from src.sheets_client import read_records

NO_PROMO = {"", "n/a"}


class Product(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    sku: str = Field(min_length=1)
    product_name: str = Field(min_length=1)
    standard_price: Decimal = Field(gt=0)
    promo_price: Decimal | None = None
    promo_start_date: date | None = None
    promo_end_date: date | None = None
    warning: str | None = None

    @model_validator(mode="before")
    @classmethod
    def check_promo(cls, row: dict) -> dict:
        """A broken promo never blocks the product: standard price is used, with a warning."""
        row = dict(row)
        no_promo = {"promo_price": None, "promo_start_date": None, "promo_end_date": None}
        price = str(row.get("promo_price", "")).strip()
        if price.lower() in NO_PROMO:
            return {**row, **no_promo}
        try:
            promo = Decimal(price)
            start = date.fromisoformat(str(row.get("promo_start_date", "")).strip())
            end = date.fromisoformat(str(row.get("promo_end_date", "")).strip())
            standard = Decimal(str(row.get("standard_price")))
        except (InvalidOperation, ValueError):
            problem = "promo price or dates missing or unreadable"
        else:
            if end < start:
                problem = "promo end date before start date"
            elif promo >= standard:
                problem = "promo price not below standard price"
            else:
                return {**row, "promo_price": promo, "promo_start_date": start, "promo_end_date": end}
        return {**row, **no_promo, "warning": f"{row.get('sku')}: {problem}, standard price used"}


class Customer(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    customer_id: str = Field(min_length=1)
    customer_name: str = Field(min_length=1)
    email_domain: str = Field(min_length=3)
    credit_limit: Decimal = Field(gt=0)
    overdue_amount: Decimal  # can be positive, zero or negative


@dataclass
class ReferenceData:
    products: dict[str, Product] = field(default_factory=dict)    # key: SKU
    customers: dict[str, Customer] = field(default_factory=dict)  # key: email domain
    warnings: list[str] = field(default_factory=list)
    available: bool = True


def _check_rows(rows, model, key, ref: ReferenceData, label: str) -> dict:
    items = {}
    for number, row in enumerate(rows, start=2):  # row 1 holds the column names
        if not any(str(value).strip() for value in row.values()):
            continue  # skip empty rows
        try:
            item = model.model_validate(row)
        except ValidationError as error:
            first = error.errors()[0]
            column = first["loc"][0] if first["loc"] else "row"
            ref.warnings.append(f"{label} row {number} skipped: {column}: {first['msg']}")
            continue
        item_key = key(item)
        if item_key in items:
            ref.warnings.append(f"{label} row {number} skipped: duplicate {item_key}")
            continue
        if getattr(item, "warning", None):
            ref.warnings.append(item.warning)
        items[item_key] = item
    return items


def load_reference_data() -> ReferenceData:
    ref = ReferenceData()
    try:
        product_rows = read_records(require("PRODUCTS_SHEET_ID"), "Products")
        customer_rows = read_records(require("CUSTOMERS_SHEET_ID"), "Customers")
    except Exception as error:  # not shared, tab renamed, no internet...
        ref.available = False
        ref.warnings.append(f"reference data unavailable: {error}")
        return ref
    ref.products = _check_rows(product_rows, Product, lambda p: p.sku.upper(), ref, "Products")
    ref.customers = _check_rows(customer_rows, Customer, lambda c: c.email_domain.lower(), ref, "Customers")
    if not ref.products or not ref.customers:
        ref.available = False  # e.g. a column was renamed, so every row failed
    return ref