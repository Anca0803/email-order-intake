"""Core business rules (contracts.md section 6). Pure functions: no API calls, easy to test."""
from datetime import date
from decimal import Decimal

from src.config import MAILBOX_API_URL
from src.input_validation import Email
from src.output_validation import LLMOutput
from src.pricing import price_for
from src.reference_data import ReferenceData

NOT_AN_ORDER = {"question", "thanks", "spam", "other"}
CENT = Decimal("0.01")


def money(value: Decimal) -> str:
    """Round to 2 decimals only when writing output (agents.md rule)."""
    return str(value.quantize(CENT))


def make_row(email_id: str, received_at: str, check_result: str, notes: list[str], *,
             customer=None, sku="", product_name="", quantity="", price="",
             line_total="", delivery_date="", priority="", order_status="new") -> list:
    """One Orders row: the 15 columns of contracts.md section 7, in order."""
    return [
        email_id,
        received_at,
        customer.customer_id if customer else "",
        customer.customer_name if customer else "",
        sku,
        product_name,
        quantity,
        price,
        line_total,
        delivery_date,
        priority,
        check_result,
        "\n".join(f"- {n}" for n in notes),
        order_status,
        f"{MAILBOX_API_URL}/emails/{email_id}",
    ]


def get_priority(output: LLMOutput, needs_review: bool, today: date) -> int:
    """Priority table from contracts.md: the first rule that matches wins."""
    d = output.requested_delivery_date
    days = (d - today).days if d else None
    if output.request_type == "complaint" or (days is not None and days <= 3):
        return 1
    if output.urgency_stated or needs_review or (days is not None and days <= 7):
        return 2
    if days is not None and days <= 30:
        return 3
    return 4


def build_rows(email: Email, output: LLMOutput, ref: ReferenceData,
               grounding_problems: list[str], today: date) -> list[list]:
    received = email.received_at.strftime("%Y-%m-%d %H:%M")
    delivery = output.requested_delivery_date.isoformat() if output.requested_delivery_date else ""
    # The email domain is used once, to find the customer (contract rule)
    customer = ref.customers.get(email.sender.split("@")[-1].lower())

    # Not an order: one row, nothing to check
    if output.request_type in NOT_AN_ORDER and not output.items:
        about = "; ".join(output.other_requests) or email.subject
        return [make_row(email.email_id, received, "not_an_order", [f"{output.request_type}: {about}"],
                         customer=customer, priority=get_priority(output, False, today))]

    # Order-level rules: every failure becomes a review reason
    problems = list(grounding_problems)
    if not ref.available:
        problems.append("reference data unavailable")
    if customer is None:
        problems.append("unknown sender domain")
    if output.request_type != "order":
        problems.append(f"request type '{output.request_type}' needs a person")
    if not output.items:
        problems.append("no items found")
    problems += [f"LLM flagged: {point}" for point in output.unclear_points]

    info = []  # notes that never block an order
    if output.urgency_stated:
        info.append(f"customer says urgent: {output.urgency_reason}")
    info += [f"also asks: {request}" for request in output.other_requests]

    # Line-level rules
    lines = []
    for n, item in enumerate(output.items, start=1):
        product = ref.products.get((item.sku or "").upper())
        line = {"product": product, "quantity": item.quantity, "price": None, "notes": []}
        if product is None:
            problems.append(f'item {n}: product not identified: "{item.product_mentioned}"')
        else:
            price, is_promo = price_for(product, email.received_at.date())
            line["price"] = price
            if is_promo:
                line["notes"].append("promo price")
            if item.customer_unit_price is not None and abs(item.customer_unit_price - price) > CENT:
                problems.append(f"item {n}: price mismatch, customer {money(item.customer_unit_price)} €, "
                                f"price list {money(price)} €")
        if item.quantity is None:
            problems.append(f"item {n}: quantity missing")
        lines.append(line)

    if customer is not None:
        if customer.overdue_amount > 0:
            problems.append(f"customer has overdue amount: {money(customer.overdue_amount)} €")
        order_total = sum((line["price"] * line["quantity"] for line in lines
                           if line["price"] is not None and line["quantity"] is not None), Decimal("0"))
        if customer.overdue_amount + order_total > customer.credit_limit:
            problems.append(f"credit limit exceeded: {money(customer.overdue_amount)} € + "
                            f"{money(order_total)} € > {money(customer.credit_limit)} €")
    
    check_result = "needs_review" if problems else "ready"
    common = {"customer": customer, "delivery_date": delivery, "order_status": "new",
              "priority": get_priority(output, bool(problems), today)}
    if not lines:
        return [make_row(email.email_id, received, check_result, problems + info, **common)]

    rows = []
    for line in lines:
        product, qty, price = line["product"], line["quantity"], line["price"]
        rows.append(make_row(
            email.email_id, received, check_result, problems + line["notes"] + info,
            sku=product.sku if product else "",
            product_name=product.product_name if product else "",
            quantity=qty if qty is not None else "",
            price=money(price) if price is not None else "",
            line_total=money(price * qty) if price is not None and qty is not None else "",
            **common,
        ))
    return rows