from shop.invoice import invoice_lines


def test_invoice_with_19_99() -> None:
    assert invoice_lines([19.99, 5.00]) == ["Subtotal: $24.99", "Tax: $2.49", "Total: $27.48"]


def test_empty_invoice() -> None:
    assert invoice_lines([]) == ["Subtotal: $0.00", "Tax: $0.00", "Total: $0.00"]
