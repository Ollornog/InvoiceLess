from decimal import Decimal

import pytest

from invoiceless.money import MoneyError, format_amount, parse_decimal, parse_paperless_monetary


@pytest.mark.parametrize("text, expected", [("1234.5", "1234.5"), ("-0.10", "-0.10"), (" 7 ", "7"), (12, "12")])
def test_parse_decimal(text, expected):
    assert parse_decimal(text) == Decimal(expected)


@pytest.mark.parametrize("bad", ["1.234,56", "abc", "", "NaN", "Infinity", True, 1.5, None])
def test_parse_decimal_rejects(bad):
    with pytest.raises(MoneyError):
        parse_decimal(bad)


@pytest.mark.parametrize("value, expected", [
    ("EUR123.45", ("EUR", Decimal("123.45"))),
    ("EUR-12.30", ("EUR", Decimal("-12.30"))),
    ("CHF7", ("CHF", Decimal("7"))),
    ("99.90", ("EUR", Decimal("99.90"))),          # no code: the default currency
    (42.5, ("EUR", Decimal("42.5"))),               # older installations: a number
    (None, None), ("", None),
])
def test_parse_paperless_monetary(value, expected):
    assert parse_paperless_monetary(value, "EUR") == expected


@pytest.mark.parametrize("bad", ["EUR 1.234,00", "12 EUR", "eur12", [], True])
def test_parse_paperless_monetary_rejects_set_but_unreadable(bad):
    with pytest.raises(MoneyError):
        parse_paperless_monetary(bad, "EUR")


def test_format_amount_has_two_decimals():
    assert format_amount(Decimal("5")) == "5.00"
    assert format_amount(Decimal("-1234.5")) == "-1234.50"
