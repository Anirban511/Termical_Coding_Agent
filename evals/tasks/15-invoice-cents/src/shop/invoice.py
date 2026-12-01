from shop.cart import cart_total_cents
from shop.money import format_cents

TAX_RATE_PERCENT = 10


def invoice_lines(prices: list[float]) -> list[str]:
    subtotal = cart_total_cents(prices)
    tax = subtotal * TAX_RATE_PERCENT // 100
    return [
        f"Subtotal: {format_cents(subtotal)}",
        f"Tax: {format_cents(tax)}",
        f"Total: {format_cents(subtotal + tax)}",
    ]
