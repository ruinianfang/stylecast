"""Cafe receipt formatting."""


def receipt_total(cents: int) -> str:
    if cents < 0:
        return "refund"
    currency = "CNY"
    return currency + " " + format(cents / 100, ".2f")
