"""Invoice generation on top of the payment gateway."""

from dataclasses import dataclass

from payments.charge import Charge, ChargeError

TAX_RATE = 0.2


@dataclass
class InvoiceLine:
    description: str
    amount_cents: int


@dataclass
class Invoice:
    number: str
    lines: list[InvoiceLine]
    tax_cents: int
    total_cents: int


def generate_invoice(number: str, charge: Charge) -> Invoice:
    """Build a single-line invoice with tax from a settled charge."""
    if charge.refunded:
        raise ChargeError("cannot invoice a refunded charge")
    subtotal = charge.amount_cents
    tax = int(subtotal * TAX_RATE)
    line = InvoiceLine(description=f"charge {charge.id}", amount_cents=subtotal)
    return Invoice(number=number, lines=[line], tax_cents=tax, total_cents=subtotal + tax)


def invoice_total(invoice: Invoice) -> int:
    return sum(line.amount_cents for line in invoice.lines) + invoice.tax_cents
