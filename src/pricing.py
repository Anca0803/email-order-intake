"""Which price applies (contracts.md section 4): decided by the EMAIL date, never today's date."""
from datetime import date
from decimal import Decimal

from src.reference_data import Product


def price_for(product: Product, email_date: date) -> tuple[Decimal, bool]:
    """Return (unit price, is_promo). Start and end dates both count."""
    if product.promo_price is not None and product.promo_start_date <= email_date <= product.promo_end_date:
        return product.promo_price, True
    return product.standard_price, False