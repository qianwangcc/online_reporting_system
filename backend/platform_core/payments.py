from __future__ import annotations


class DemoCheckout:
    """Records a purchase without taking card details."""

    def charge(self, amount: int) -> str:
        if amount < 0:
            raise ValueError("amount")
        return "demo"
