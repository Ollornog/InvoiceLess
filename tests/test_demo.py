"""The synthetic demo statement reads back, balances, and its payments are found by the engine."""
from datetime import date, timedelta
from decimal import Decimal

from invoiceless.demo import demo_statement
from invoiceless.importers.camt053 import parse
from invoiceless.matching.engine import Engine
from invoiceless.models import Invoice
from invoiceless.store import Store

TODAY = date(2026, 12, 1)


def invoices(n=8):
    return [Invoice(document_id=100 + k, title=f"Invoice {k}", amount=Decimal(f"{100 + 37 * k}.{k}0"),
                    currency="EUR", invoice_number=f"RE-2026-{k:04d}", iban="DE89370400440532013000",
                    correspondent="Example Supplier Ltd", created=TODAY - timedelta(days=30 + k)) for k in range(n)]


def test_demo_statement_balances_and_matches(tmp_path):
    invs = invoices()
    [parsed] = parse(demo_statement(invs, TODAY), "demo.xml")
    txs = parsed.transactions
    assert parsed.statement.opening_balance == Decimal("5000.00")
    assert len(txs) == 4 + 1 + 1 + 4 + 1   # singles, group, discount, income/shop/fee, batch split in two
    with Store(tmp_path / "d.sqlite3") as store:
        sid = store.add_statement(parsed.statement, txs).statement_id
        stored = store.transactions(statement_id=sid)
    engine = Engine()
    best = {t.remittance: (engine.suggest(t, invs) or [None])[0] for t in stored}
    paid = {s.document_ids for s in best.values() if s}
    newest = sorted(invs, key=lambda i: i.created, reverse=True)
    for inv in newest[:4]:
        assert (inv.document_id,) in paid, inv
    assert tuple(sorted(i.document_id for i in newest[4:6])) in paid      # the collective payment
    discount = next(s for r, s in best.items() if "discount" in r)
    assert discount.document_ids == (newest[6].document_id,) and discount.reasons[0].code == "amount_close"
    assert best["Account fee"] is None and best["Order 304-555 online purchase"] is None


def test_demo_without_invoices_still_balances():
    [parsed] = parse(demo_statement([], TODAY))
    assert len(parsed.transactions) == 5


def test_demo_is_deterministic():
    assert demo_statement(invoices(), TODAY) == demo_statement(invoices(), TODAY)
