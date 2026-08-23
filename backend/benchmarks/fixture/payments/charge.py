"""Payment charging for the bench app.

Card charges with idempotency keys and refund handling.
"""

import secrets
from dataclasses import dataclass


class ChargeError(Exception):
    pass


@dataclass
class Charge:
    id: str
    amount_cents: int
    currency: str
    refunded: bool = False


class PaymentGateway:
    """Processes card charges; idempotent on caller-supplied keys."""

    def __init__(self) -> None:
        self.charges: dict[str, Charge] = {}

    def charge_card(self, idempotency_key: str, amount_cents: int, currency: str = "usd") -> Charge:
        if amount_cents <= 0:
            raise ChargeError("amount must be positive")
        existing = self.charges.get(idempotency_key)
        if existing is not None:
            return existing
        charge = Charge(
            id=f"ch_{secrets.token_hex(8)}",
            amount_cents=amount_cents,
            currency=currency,
        )
        self.charges[idempotency_key] = charge
        return charge

    def refund(self, charge_id: str) -> Charge:
        for charge in self.charges.values():
            if charge.id == charge_id:
                if charge.refunded:
                    raise ChargeError("already refunded")
                charge.refunded = True
                return charge
        raise ChargeError("unknown charge")
