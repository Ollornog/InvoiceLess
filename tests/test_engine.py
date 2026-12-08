"""Matching engine: each reason on its own, groups, ties, nothing to suggest."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from invoiceless.matching.engine import Engine, EngineConfig, name_similarity, number_in_text
from invoiceless.models import Invoice, Transaction

PAY = date(2026, 11, 20)


def tx(amount="-149.50", name="", iban="", text="", tid=1):
    return Transaction(booking_date=PAY, amount=Decimal(amount), currency="EUR", counterparty_name=name,
                       counterparty_iban=iban, remittance=text, id=tid)


def inv(doc, amount="149.50", number="", iban="", corr="", days_before=10, currency="EUR"):
    return Invoice(document_id=doc, title=f"doc {doc}", amount=Decimal(amount) if amount else None,
                   currency=currency, invoice_number=number, iban=iban, correspondent=corr,
                   created=PAY - timedelta(days=days_before))


def codes(s):
    return [r.code for r in s.reasons]


E = Engine()


def test_amount_alone_and_unique_is_suggested():
    [s] = E.suggest(tx(), [inv(1), inv(2, "99.00")])
    assert s.document_ids == (1,) and codes(s) == ["amount_exact", "date_window"] and s.score == 45


def test_amount_alone_but_ambiguous_is_not_suggested():
    assert E.suggest(tx(), [inv(1), inv(2)]) == []


def test_invoice_number_in_text_decides_between_equal_amounts():
    out = E.suggest(tx(text="Payment RE 2026-0042 thanks"), [inv(1, number="RE-2026-0041"), inv(2, number="RE-2026-0042")])
    assert [s.document_ids for s in out] == [(2,)]
    assert codes(out[0]) == ["amount_exact", "invoice_number", "date_window"] and out[0].score == 85


def test_iban_and_name_add_up_and_are_explained():
    [s] = E.suggest(tx(name="EXAMPLE SUPPLIER LIMITED", iban="DE89370400440532013000"),
                    [inv(1, iban="DE89370400440532013000", corr="Example Supplier Ltd")])
    assert codes(s) == ["amount_exact", "iban", "name_strong", "date_window"] and s.score == 95
    assert "Example Supplier Ltd" in s.reasons[2].detail


def test_score_is_the_sum_of_the_reasons():
    for s in E.suggest(tx(name="Example Supplier", text="RE-2026-0042"),
                       [inv(1, number="RE-2026-0042", corr="Example Supplier Ltd"), inv(2, "150.00", corr="Example Supplier")]):
        assert s.score == sum(r.points for r in s.reasons)


def test_cash_discount_is_a_close_amount():
    [s] = E.suggest(tx("-146.51", text="RE-2026-0042 less 2%"), [inv(1, number="RE-2026-0042")])
    assert codes(s)[0] == "amount_close" and "-2.99" in s.reasons[0].detail and "2.0 %" in s.reasons[0].detail


def test_too_far_off_is_no_amount_reason():
    out = E.suggest(tx("-120.00", text="RE-2026-0042"), [inv(1, number="RE-2026-0042")])
    assert codes(out[0]) == ["invoice_number", "date_window"]


def test_date_outside_the_window_costs_points():
    [s] = E.suggest(tx(text="RE-2026-0042"), [inv(1, number="RE-2026-0042", days_before=400)])
    assert codes(s) == ["amount_exact", "invoice_number", "date_outside"] and s.score == 65
    [late] = E.suggest(tx(text="RE-2026-0042"), [inv(1, number="RE-2026-0042", days_before=-31)])
    assert codes(late)[-1] == "date_outside"
    [edge] = E.suggest(tx(text="RE-2026-0042"), [inv(1, number="RE-2026-0042", days_before=-30)])
    assert codes(edge)[-1] == "date_window"


def test_collective_transfer_finds_the_group():
    invoices = [inv(1, "100.00", "RE-7001", corr="Sample Office Supplies GmbH"),
                inv(2, "200.00", "RE-7002", corr="Sample Office Supplies GmbH"),
                inv(3, "149.50", "RE-7003", corr="Sample Office Supplies GmbH"),
                inv(4, "49.50", "XX-1", corr="Someone Else AG")]
    out = E.suggest(tx("-449.50", name="Sample Office Supplies", text="RE-7001 RE-7002 RE-7003"), invoices)
    assert out[0].document_ids == (1, 2, 3)
    assert out[0].reasons[0].code == "sum_exact" and "3 invoices add up to 449.50" in out[0].reasons[0].detail
    assert out[0].score == 40 + (3 * (40 + 20)) // 3
    assert all(4 not in s.document_ids for s in out)    # no signal, no group membership


def test_group_members_need_a_signal():
    invoices = [inv(1, "100.00", "RE-7001"), inv(2, "200.00"), inv(3, "149.50", "RE-7003")]
    assert all(len(s.document_ids) == 1 for s in E.suggest(tx("-449.50", text="RE-7001 RE-7003"), invoices))


def test_no_group_search_when_one_invoice_has_the_exact_amount():
    out = E.suggest(tx("-300.00", name="Sample Office"), [inv(1, "300.00", corr="Sample Office"),
                                                         inv(2, "100.00", corr="Sample Office"),
                                                         inv(3, "200.00", corr="Sample Office")])
    assert [s.document_ids for s in out] == [(1,)]


def test_group_size_is_bounded():
    invoices = [inv(n, "10.00", f"RE-{9000 + n}") for n in range(1, 7)]
    text = " ".join(f"RE-{9000 + n}" for n in range(1, 7))
    big = Engine(EngineConfig(max_suggestions=100))
    assert {len(s.document_ids) for s in big.suggest(tx("-40.00", text=text), invoices)} == {1, 4}
    assert {len(s.document_ids) for s in big.suggest(tx("-60.00", text=text), invoices)} == {1}   # 6 > 4
    small = Engine(EngineConfig(max_group_size=2, max_suggestions=100))
    assert {len(s.document_ids) for s in small.suggest(tx("-30.00", text=text), invoices)} == {1}


def test_nothing_matches():
    assert E.suggest(tx("-12.00", text="Account fee"), [inv(1), inv(2, "99.00", number="RE-1234")]) == []
    assert E.suggest(tx(), []) == []


def test_other_currency_and_missing_amount_are_skipped():
    assert E.suggest(tx(), [inv(1, currency="CHF")]) == []
    [s] = E.suggest(tx(text="RE-2026-0042"), [inv(1, amount=None, number="RE-2026-0042")])
    assert codes(s) == ["invoice_number", "date_window"]


def test_ranking_and_limit():
    invoices = [inv(n, f"148.{n}0", corr="Example Supplier Ltd") for n in range(1, 9)]   # close amounts, tied
    invoices.append(inv(20, "149.50", number="RE-2026-0042"))
    out = Engine(EngineConfig(max_suggestions=3, min_score=0)).suggest(tx(name="Example Supplier Ltd", text="RE-2026-0042"), invoices)
    assert len(out) == 3 and out[0].document_ids == (20,)
    assert [s.score for s in out] == sorted((s.score for s in out), reverse=True)
    assert [s.document_ids for s in out[1:]] == [(1,), (2,)]   # ties: lower document id first


def test_name_or_iban_alone_is_no_suggestion():
    same = dict(iban="DE89370400440532013000", corr="Example Supplier Ltd")
    assert E.suggest(tx("-500.00", name="Example Supplier", iban=same["iban"]), [inv(1, "20.00", **same)]) == []


def test_min_score_filters_weak_hints():
    weak = Engine(EngineConfig(min_score=50))
    assert weak.suggest(tx(), [inv(1)]) == []          # unique amount alone: 45 points
    assert len(E.suggest(tx(), [inv(1)])) == 1


def test_unstored_transaction_is_refused():
    with pytest.raises(ValueError):
        E.suggest(tx(tid=None), [inv(1)])


@pytest.mark.parametrize("number, text, hit", [
    ("RE-2026-0042", "re 2026 0042", True), ("RE-2026-0042", "RE-2026-00421", True),
    ("12", "Invoice 12", False), ("ABCD", "abcd", False), ("A-123", "a123", True), ("", "x", False),
])
def test_number_in_text(number, text, hit):
    assert number_in_text(number, text) is hit


@pytest.mark.parametrize("a, b, low, high", [
    ("Example Supplier Ltd", "EXAMPLE SUPPLIER GMBH", 1.0, 1.0),
    ("Example Supplier", "Example Supplier Holding", 1.0, 1.0),
    ("Example Supplier", "Exampel Suplier", 0.85, 1.0),
    ("Example Supplier", "Totally Different", 0.0, 0.5),
    ("", "Example", 0.0, 0.0), ("GmbH", "AG", 0.0, 0.0),
])
def test_name_similarity(a, b, low, high):
    assert low <= name_similarity(a, b) <= high
