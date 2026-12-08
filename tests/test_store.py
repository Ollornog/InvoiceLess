"""The SQLite store round-trips every entity and guards the transaction states."""
from datetime import date
from decimal import Decimal

import pytest

from invoiceless.models import (
    Reason, SourceFormat, Statement, Suggestion, SuggestionState, Transaction, TransactionState,
)
from invoiceless.store import SCHEMA_VERSION, Store, StoreError

ACCOUNT = "AT61 1904 3002 3457 3201"   # the IBAN example of the standard, not a real account


def statement(sha="a" * 64, **extra):
    return Statement(account_iban=ACCOUNT, currency="EUR", opening_balance=Decimal("1000.00"),
                     closing_balance=Decimal("850.50"), source_format=SourceFormat.CAMT053,
                     source_name="2026-11.xml", source_sha256=sha, period_start=date(2026, 11, 1),
                     period_end=date(2026, 11, 30), bank_statement_id="2026/11", **extra)


def tx(amount="-149.50", ref="E2E-1", remittance="Invoice RE-2026-0042", **extra):
    return Transaction(booking_date=date(2026, 11, 3), amount=Decimal(amount), currency="EUR",
                       counterparty_name="Example Supplier Ltd", counterparty_iban="DE89 3704 0044 0532 0130 00",
                       remittance=remittance, end_to_end_id=ref, **extra)


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "t.sqlite3") as s:
        yield s


def test_statement_and_transactions_round_trip(store):
    result = store.add_statement(statement(), [tx(), tx("12.00", "E2E-2")])
    assert (result.inserted, result.duplicates) == (2, 0)
    st = store.get_statement(result.statement_id)
    assert st.account_iban == "AT611904300234573201"
    assert (st.opening_balance, st.closing_balance) == (Decimal("1000.00"), Decimal("850.50"))
    assert (st.source_format, st.period_end, st.bank_statement_id) == (SourceFormat.CAMT053, date(2026, 11, 30), "2026/11")
    assert st.imported_at is not None
    got = store.transactions(statement_id=result.statement_id)
    assert [t.amount for t in got] == [Decimal("-149.50"), Decimal("12.00")]
    assert got[0].counterparty_iban == "DE89370400440532013000"
    assert got[0].remittance == "Invoice RE-2026-0042" and got[0].state is TransactionState.OPEN
    assert store.get_transaction(got[0].id) == got[0]


def test_same_file_twice_is_refused(store):
    store.add_statement(statement(), [tx()])
    with pytest.raises(StoreError, match="already imported"):
        store.add_statement(statement(), [tx()])


def test_overlapping_statement_skips_known_transactions(store):
    store.add_statement(statement(), [tx(), tx("12.00", "E2E-2")])
    result = store.add_statement(statement(sha="b" * 64), [tx("12.00", "E2E-2"), tx("-5.00", "E2E-3")])
    assert (result.inserted, result.duplicates) == (1, 1)
    assert len(store.transactions()) == 3


def test_equal_bookings_in_one_statement_are_both_kept(store):
    same = dict(ref="NOTPROVIDED", remittance="Coffee")
    result = store.add_statement(statement(), [tx("-3.20", **same), tx("-3.20", **same)])
    assert (result.inserted, result.duplicates) == (2, 0)
    again = store.add_statement(statement(sha="c" * 64), [tx("-3.20", **same), tx("-3.20", **same), tx("-3.20", **same)])
    assert (again.inserted, again.duplicates) == (1, 2)


def test_dedup_key_without_reference_uses_counterparty_and_text():
    a = tx(ref="NOTPROVIDED")
    b = tx(ref="NOTPROVIDED", remittance="Invoice RE-2026-0043")
    assert a.dedup_key(ACCOUNT) != b.dedup_key(ACCOUNT)
    assert a.dedup_key(ACCOUNT) == tx(ref="NOTPROVIDED").dedup_key(ACCOUNT.replace(" ", ""))
    assert tx(ref="").dedup_key(ACCOUNT) == a.dedup_key(ACCOUNT)   # placeholder identifies nothing
    assert tx(ref="E2E-1").dedup_key(ACCOUNT) != tx(ref="E2E-9").dedup_key(ACCOUNT)


def test_states_and_their_guards(store):
    sid = store.add_statement(statement(), [tx()]).statement_id
    t = store.transactions(statement_id=sid)[0]
    store.set_transaction_state(t.id, TransactionState.RECEIPT_MISSING)
    assert store.transactions(state=TransactionState.RECEIPT_MISSING)[0].id == t.id
    assert store.transactions(state=TransactionState.OPEN) == []
    with pytest.raises(StoreError, match="only through a confirmation"):
        store.set_transaction_state(t.id, TransactionState.ALLOCATED)
    store.confirm(t.id, [(7, Decimal("149.50"))])
    with pytest.raises(StoreError, match="is allocated"):
        store.set_transaction_state(t.id, TransactionState.OPEN)


def test_suggestions_replace_and_rejections_are_remembered(store):
    t = store.transactions(statement_id=store.add_statement(statement(), [tx()]).statement_id)[0]
    reasons = (Reason("amount_exact", 40, "149.50"), Reason("invoice_number", 40, "RE-2026-0042"))
    first = store.replace_suggestions(t.id, [Suggestion(t.id, (7,), 80, reasons), Suggestion(t.id, (9, 8), 50)])
    assert [s.document_ids for s in first] == [(7,), (8, 9)]
    assert store.suggestions(t.id)[0].reasons == reasons
    store.reject_suggestion(first[0].id)
    assert [s.document_ids for s in store.suggestions(t.id)] == [(8, 9)]
    assert store.rejected_document_sets(t.id) == {(7,)}
    again = store.replace_suggestions(t.id, [Suggestion(t.id, (7,), 90), Suggestion(t.id, (11,), 30)])
    assert [s.document_ids for s in again] == [(11,)]
    shown = store.suggestions(t.id, include_rejected=True)
    assert {(s.document_ids, s.state) for s in shown} == {((7,), SuggestionState.REJECTED),
                                                         ((11,), SuggestionState.PROPOSED)}
    with pytest.raises(StoreError):
        store.reject_suggestion(first[0].id)   # already rejected


def test_suggestion_for_another_transaction_is_refused(store):
    t = store.transactions(statement_id=store.add_statement(statement(), [tx()]).statement_id)[0]
    with pytest.raises(StoreError):
        store.replace_suggestions(t.id, [Suggestion(t.id + 1, (7,), 10)])


def test_confirm_collective_payment_and_write_marks(store):
    t = store.transactions(statement_id=store.add_statement(statement(), [tx()]).statement_id)[0]
    s = store.replace_suggestions(t.id, [Suggestion(t.id, (7, 8), 70)])[0]
    allocs = store.confirm(t.id, [(7, Decimal("100.00")), (8, Decimal("49.50"))], confirmed_by="alex",
                           suggestion_id=s.id)
    assert [(a.document_id, a.amount, a.confirmed_by) for a in allocs] == [(7, Decimal("100.00"), "alex"),
                                                                           (8, Decimal("49.50"), "alex")]
    assert store.get_transaction(t.id).state is TransactionState.ALLOCATED
    assert store.suggestions(t.id)[0].state is SuggestionState.CONFIRMED
    assert [a.id for a in store.pending_writes()] == [a.id for a in allocs]
    store.mark_written(allocs[0].id)
    assert [a.id for a in store.pending_writes()] == [allocs[1].id]
    assert store.allocations(t.id)[0].written_at is not None
    with pytest.raises(StoreError):
        store.mark_written(allocs[0].id)
    with pytest.raises(StoreError, match="already allocated"):
        store.confirm(t.id, [(9, Decimal("149.50"))])


@pytest.mark.parametrize("shares, message", [
    ([], "at least one"),
    ([(7, Decimal("100.00"))], "add up to 100.00"),
    ([(7, Decimal("149.50")), (7, Decimal("0.00"))], "twice"),
    ([(7, Decimal("150.50")), (8, Decimal("-1.00"))], "positive"),
])
def test_confirm_refuses_wrong_shares(store, shares, message):
    t = store.transactions(statement_id=store.add_statement(statement(), [tx()]).statement_id)[0]
    with pytest.raises(StoreError, match=message):
        store.confirm(t.id, shares)
    assert store.get_transaction(t.id).state is TransactionState.OPEN
    assert store.allocations(t.id) == []


def test_confirm_with_foreign_suggestion_rolls_back(store):
    sid = store.add_statement(statement(), [tx(), tx("-20.00", "E2E-2")]).statement_id
    a, b = store.transactions(statement_id=sid)
    s = store.replace_suggestions(b.id, [Suggestion(b.id, (7,), 10)])[0]
    with pytest.raises(StoreError, match="does not belong"):
        store.confirm(a.id, [(7, Decimal("149.50"))], suggestion_id=s.id)
    assert store.allocations(a.id) == [] and store.get_transaction(a.id).state is TransactionState.OPEN


def test_statement_document_link(store):
    sid = store.add_statement(statement(), []).statement_id
    store.set_statement_document(sid, 42)
    assert store.get_statement(sid).paperless_document_id == 42
    with pytest.raises(StoreError):
        store.set_statement_document(sid + 1, 42)


def test_schema_version_is_set_and_checked(tmp_path):
    path = tmp_path / "v.sqlite3"
    with Store(path) as s:
        assert s.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        s.db.execute("PRAGMA user_version = 99")
    with pytest.raises(StoreError, match="schema 99"):
        Store(path)
    with Store(tmp_path / "w.sqlite3") as s:   # reopening a current file works
        pass
    with Store(tmp_path / "w.sqlite3") as s:
        assert s.transactions() == []


def test_unknown_ids_raise(store):
    for call in (lambda: store.get_statement(1), lambda: store.get_transaction(1),
                 lambda: store.set_transaction_state(1, TransactionState.OPEN)):
        with pytest.raises(StoreError):
            call()
