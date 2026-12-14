"""Money from the API is a decimal string in INR. It is shown with Decimal, never float."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

LAKH = Decimal("100000")
MAX_AMOUNT = Decimal("1e12")  # ₹1 lakh crore: no motor payout comes near it


def rupees(value: str | None) -> str:
    """'240000.00' -> '₹2,40,000.00 (₹2.40 lakh)'. None or a bad value -> '—'."""
    if value is None:
        return "—"
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError):
        return "—"
    sign = "-" if amount < 0 else ""
    whole, _, paise = f"{abs(amount):.2f}".partition(".")
    # Indian grouping: last three digits, then pairs.
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    grouped = ",".join([*groups, tail]) if groups else tail
    lakh = (abs(amount) / LAKH).quantize(Decimal("0.01"))
    return f"{sign}₹{grouped}.{paise} ({sign}₹{lakh} lakh)"


def valid_amount(text: str) -> str | None:
    """A user-typed amount as the API's decimal string, or None."""
    try:
        amount = Decimal(text.replace(",", "").strip())
        if not amount.is_finite() or amount <= 0 or amount >= MAX_AMOUNT:
            return None
        if amount != amount.quantize(Decimal("0.01")):
            return None
    except InvalidOperation:
        return None
    return f"{amount:.2f}"
