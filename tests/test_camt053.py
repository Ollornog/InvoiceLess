"""CAMT.053 reader and the balance check (ADR-3)."""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from invoiceless.demo import Entry, build_camt053
from invoiceless.importers.balance import StatementRejected, check_balance, require_balance
from invoiceless.importers.camt053 import parse
from invoiceless.models import SourceFormat

V02 = (Path(__file__).parent / "fixtures" / "camt053-v02.xml").read_bytes()
D = date(2026, 11, 3)


def test_v02_statement():
    [parsed] = parse(V02, "2026-11.xml")
    st, txs = parsed.statement, parsed.transactions
    assert (st.account_iban, st.currency, st.source_format) == ("AT611904300234573201", "EUR", SourceFormat.CAMT053)
    assert (st.opening_balance, st.closing_balance) == (Decimal("1000.00"), Decimal("1456.20"))   # PRCD as opening
    assert (st.period_start, st.period_end, st.bank_statement_id) == (date(2026, 11, 1), date(2026, 11, 30), "11")
    # PDNG left out; the batch entry is split by its v02 `AmtDtls/TxAmt` amounts.
    assert [t.amount for t in txs] == [Decimal("-149.50"), Decimal("700.00"), Decimal("-50.00"), Decimal("-30.00"),
                                       Decimal("-14.30")]
    pay, income, clean, freight, fee = txs
    assert (clean.counterparty_name, freight.end_to_end_id) == ("Sample Cleaning e.U.", "E2E-B2")
    assert (pay.counterparty_name, pay.counterparty_iban) == ("Example Supplier Ltd", "DE89370400440532013000")
    assert pay.remittance == "Invoice RE-2026-0042 | customer 4711"
    assert (pay.end_to_end_id, pay.bank_reference, pay.value_date) == ("E2E-0001", "SYN-0001", D)
    assert (income.counterparty_name, income.booking_date) == ("Demo Customer OG", date(2026, 11, 10))  # DtTm
    assert income.remittance == "RF18539007547034"
    assert (fee.counterparty_name, fee.remittance) == ("", "Account fee November")


def test_v08_batch_entry_is_split_and_party_comes_from_pty():
    entries = [
        Entry(D, Decimal("-300.00"), info="batch", details=[
            Entry(D, Decimal("-120.00"), "Sample Cleaning e.U.", "NL91ABNA0417164300", "Cleaning 11", "E1"),
            Entry(D, Decimal("-180.00"), "Example Logistics GmbH", "GB82WEST12345698765432", "Freight 11", "E2")]),
        Entry(D, Decimal("55.00"), "Demo Customer OG", "DE89370400440532013000", "AR-118"),
    ]
    [parsed] = parse(build_camt053(entries, opening=Decimal("100.00")))
    txs = parsed.transactions
    assert [(t.amount, t.counterparty_name, t.end_to_end_id) for t in txs] == [
        (Decimal("-120.00"), "Sample Cleaning e.U.", "E1"), (Decimal("-180.00"), "Example Logistics GmbH", "E2"),
        (Decimal("55.00"), "Demo Customer OG", "NOTPROVIDED")]
    assert txs[0].remittance == "Cleaning 11 | batch"
    assert txs[0].bank_reference == "" and txs[2].bank_reference.startswith("DEMO-")
    # Same date, no own reference: the parts must still be told apart by the store's duplicate check.
    assert txs[0].dedup_key("AT61") != txs[1].dedup_key("AT61")
    assert parsed.statement.closing_balance == Decimal("-145.00")   # DBIT closing balance is negative


def test_split_parts_with_equal_amounts_are_not_duplicates(tmp_path):
    from invoiceless.store import Store
    entries = [Entry(D, Decimal("-300.00"), info="batch", details=[
        Entry(D, Decimal("-150.00"), "A Ltd", "", "same"), Entry(D, Decimal("-150.00"), "B Ltd", "", "same")])]
    [parsed] = parse(build_camt053(entries, opening=Decimal("0")))
    with Store(tmp_path / "s.sqlite3") as store:
        result = store.add_statement(parsed.statement, parsed.transactions)
    assert (result.inserted, result.duplicates) == (2, 0)


def test_batch_details_that_do_not_add_up_stay_one_transaction():
    entries = [Entry(D, Decimal("-300.00"), "Bank batch", details=[
        Entry(D, Decimal("-100.00"), "A Ltd", "", "x"), Entry(D, Decimal("-100.00"), "B Ltd", "", "y")])]
    [parsed] = parse(build_camt053(entries, opening=Decimal("0")))
    assert [t.amount for t in parsed.transactions] == [Decimal("-300.00")]


def test_broken_balance_is_rejected_with_the_numbers():
    data = build_camt053([Entry(D, Decimal("-10.00"), "A Ltd")], opening=Decimal("100.00"), closing=Decimal("91.00"))
    with pytest.raises(StatementRejected) as err:
        parse(data, "broken.xml")
    assert "90.00" in str(err.value) and "91.00" in str(err.value) and "-1.00" in str(err.value)


def test_balance_result_explains_itself():
    [parsed] = parse(V02)
    result = check_balance(parsed.statement, parsed.transactions)
    assert result.ok and result.difference == 0 and "1456.20" in result.explain()
    with pytest.raises(StatementRejected, match="does not add up|do not add up"):
        require_balance(parsed.statement, parsed.transactions[:-1])


def test_foreign_currency_transaction_is_rejected():
    [parsed] = parse(V02)
    parsed.transactions[0].currency = "USD"
    with pytest.raises(StatementRejected, match="USD"):
        require_balance(parsed.statement, parsed.transactions)


@pytest.mark.parametrize("data, needle", [
    (b"not xml", "not well-formed"),
    (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>', "DTD"),
    (b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.052.001.08"/>', "not a CAMT.053"),
    (b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt/></Document>', "no statement"),
    (V02.replace(b"<Cd>CLBD</Cd>", b"<Cd>XXXX</Cd>"), r"closing \(CLBD\)"),
    (V02.replace(b"<Dt>2026-11-03</Dt></BookgDt>", b"<Dt>2026-13-03</Dt></BookgDt>"), "2026-13-03"),
    (V02.replace(b">149.50</Amt><CdtDbtInd>DBIT", b">14x.50</Amt><CdtDbtInd>DBIT"), "not an amount"),
    (V02.replace(b"<CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK", b"<CdtDbtInd>XXXX</CdtDbtInd><Sts>BOOK", 1), "indicator"),
    (V02.replace(b"<Sts>BOOK</Sts>", b"<Sts>BOOK</Sts><RvslInd>true</RvslInd>", 1), "reversal"),
    (V02.replace(b"<BookgDt><Dt>2026-11-03</Dt></BookgDt>", b""), "booking date missing"),
])
def test_bad_input_is_rejected(data, needle):
    with pytest.raises(StatementRejected, match=needle):
        parse(data, "x.xml")


def test_oversized_file_is_rejected(monkeypatch):
    from invoiceless.importers import camt053
    monkeypatch.setattr(camt053, "MAX_BYTES", 100)
    with pytest.raises(StatementRejected, match="larger"):
        parse(V02)


def test_several_statements_get_their_own_identity():
    one = V02.split(b"<Stmt>")[1].split(b"</Stmt>")[0]
    doubled = V02.replace(b"</Stmt>", b"</Stmt><Stmt>" + one.replace(b"<IBAN>AT61", b"<IBAN>AT62", 1) + b"</Stmt>", 1)
    a, b = parse(doubled)
    assert a.statement.source_sha256 != b.statement.source_sha256
    assert b.statement.account_iban == "AT621904300234573201"
