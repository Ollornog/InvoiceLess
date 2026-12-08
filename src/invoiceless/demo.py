"""Synthetic CAMT.053 statements: for trying the interface without real bank files, and for tests.

`demo_statement` builds a statement that pays some of the open invoices of the connected Paperless (exact
amounts, invoice numbers in the remittance text, one collective transfer, one cash discount) and adds bookings
without a document (bank fee, a shop purchase), so every part of the flow can be clicked through. Nothing of it
is a real booking; the account is the IBAN example of the standard.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from xml.sax.saxutils import escape

from .models import Invoice
from .money import CENT, format_amount

DEMO_ACCOUNT = "AT611904300234573201"       # IBAN example of the standard, not a real account
NAMESPACE = "urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"


@dataclass
class Entry:
    booking_date: date
    amount: Decimal                         # signed: + money in, - money out
    name: str = ""
    iban: str = ""
    remittance: str = ""
    end_to_end_id: str = "NOTPROVIDED"
    details: list[Entry] = field(default_factory=list)   # batch entry: one detail per payment
    info: str = ""                          # additional entry information (e.g. "Account fee")


def _party_xml(entry: Entry) -> str:
    if not entry.name and not entry.iban:
        return ""
    role = "Cdtr" if entry.amount < 0 else "Dbtr"
    name = f"<{role}><Pty><Nm>{escape(entry.name)}</Nm></Pty></{role}>" if entry.name else ""
    acct = f"<{role}Acct><Id><IBAN>{escape(entry.iban)}</IBAN></Id></{role}Acct>" if entry.iban else ""
    return f"<RltdPties>{name}{acct}</RltdPties>"


def _tx_xml(entry: Entry, currency: str, with_amount: bool) -> str:
    amount = ""
    if with_amount:
        ind = "CRDT" if entry.amount >= 0 else "DBIT"
        amount = (f'<Amt Ccy="{currency}">{format_amount(abs(entry.amount))}</Amt><CdtDbtInd>{ind}</CdtDbtInd>')
    rmt = f"<RmtInf><Ustrd>{escape(entry.remittance)}</Ustrd></RmtInf>" if entry.remittance else ""
    return (f"<TxDtls><Refs><EndToEndId>{escape(entry.end_to_end_id)}</EndToEndId></Refs>{amount}"
            f"{_party_xml(entry)}{rmt}</TxDtls>")


def build_camt053(entries: Sequence[Entry], *, opening: Decimal, account: str = DEMO_ACCOUNT,
                  currency: str = "EUR", statement_id: str = "DEMO-1", closing: Decimal | None = None) -> bytes:
    """A camt.053.001.08 document with one statement. `closing` defaults to the correct closing balance."""
    if closing is None:
        closing = opening + sum((e.amount for e in entries), Decimal(0))
    dates = [e.booking_date for e in entries] or [date.today()]
    start, end = min(dates), max(dates)

    def bal(code: str, amount: Decimal, day: date) -> str:
        ind = "CRDT" if amount >= 0 else "DBIT"
        return (f"<Bal><Tp><CdOrPrtry><Cd>{code}</Cd></CdOrPrtry></Tp><Amt Ccy=\"{currency}\">"
                f"{format_amount(abs(amount))}</Amt><CdtDbtInd>{ind}</CdtDbtInd><Dt><Dt>{day.isoformat()}</Dt></Dt></Bal>")

    ntry = []
    for n, e in enumerate(entries, 1):
        ind = "CRDT" if e.amount >= 0 else "DBIT"
        details = "".join(_tx_xml(d, currency, True) for d in e.details) if e.details else _tx_xml(e, currency, False)
        info = f"<AddtlNtryInf>{escape(e.info)}</AddtlNtryInf>" if e.info else ""
        ntry.append(
            f'<Ntry><NtryRef>{n}</NtryRef><Amt Ccy="{currency}">{format_amount(abs(e.amount))}</Amt>'
            f"<CdtDbtInd>{ind}</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts>"
            f"<BookgDt><Dt>{e.booking_date.isoformat()}</Dt></BookgDt><ValDt><Dt>{e.booking_date.isoformat()}</Dt></ValDt>"
            f"<AcctSvcrRef>DEMO-{statement_id}-{n}</AcctSvcrRef><BkTxCd/>"
            f"<NtryDtls>{details}</NtryDtls>{info}</Ntry>")
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<Document xmlns="{NAMESPACE}"><BkToCstmrStmt>'
        f"<GrpHdr><MsgId>{escape(statement_id)}</MsgId><CreDtTm>{end.isoformat()}T23:00:00</CreDtTm></GrpHdr>"
        f"<Stmt><Id>{escape(statement_id)}</Id><ElctrncSeqNb>1</ElctrncSeqNb>"
        f"<FrToDt><FrDtTm>{start.isoformat()}T00:00:00</FrDtTm><ToDtTm>{end.isoformat()}T23:59:59</ToDtTm></FrToDt>"
        f"<Acct><Id><IBAN>{escape(account)}</IBAN></Id><Ccy>{currency}</Ccy></Acct>"
        f"{bal('OPBD', opening, start)}{bal('CLBD', closing, end)}{''.join(ntry)}</Stmt></BkToCstmrStmt></Document>")
    return xml.encode("utf-8")


def demo_entries(invoices: Sequence[Invoice], today: date) -> list[Entry]:
    """Bookings that pay some of `invoices` in the ways real payments do, plus bookings without a document."""
    usable = sorted((i for i in invoices if i.amount is not None and i.amount > 0),
                    key=lambda i: (i.created or today, i.document_id), reverse=True)[:12]
    day = lambda n: today - timedelta(days=n)  # noqa: E731
    entries: list[Entry] = []
    singles, rest = usable[:4], usable[4:]
    for n, inv in enumerate(singles):
        text = f"Invoice {inv.invoice_number}" if inv.invoice_number and n != 2 else f"Payment {inv.title[:40]}"
        entries.append(Entry(day(20 - n * 3), -inv.amount, inv.correspondent or "Example Supplier Ltd",
                             inv.iban, text, f"DEMO-E2E-{inv.document_id}"))
    if len(rest) >= 2:   # one collective transfer over two invoices of the same remittance
        a, b = rest[0], rest[1]
        numbers = ", ".join(x.invoice_number or f"doc {x.document_id}" for x in (a, b))
        entries.append(Entry(day(8), -(a.amount + b.amount), a.correspondent or "Example Supplier Ltd",
                             a.iban, f"Collective payment {numbers}", "DEMO-E2E-GROUP"))
    if len(rest) >= 3:   # cash discount: 2 % less than the invoice
        c = rest[2]
        paid = (c.amount * Decimal("0.98")).quantize(CENT)
        entries.append(Entry(day(6), -paid, c.correspondent or "Example Supplier Ltd", c.iban,
                             f"{c.invoice_number or c.title[:30]} less 2 % discount", "DEMO-E2E-DISCOUNT"))
    entries += [
        Entry(day(15), Decimal("1200.00"), "Demo Customer OG", "DE89370400440532013000", "AR-2026-118 thank you"),
        Entry(day(12), Decimal("-23.90"), "Sample Bookshop", "", "Order 304-555 online purchase"),
        Entry(day(4), Decimal("-12.00"), info="Account fee"),
        Entry(day(2), Decimal("-300.00"), info="Collective order (bank batch)", details=[
            Entry(day(2), Decimal("-150.00"), "Sample Cleaning e.U.", "NL91ABNA0417164300", "Cleaning November"),
            Entry(day(2), Decimal("-150.00"), "Example Logistics GmbH", "GB82WEST12345698765432", "Freight 11/2026"),
        ]),
    ]
    entries.sort(key=lambda e: e.booking_date)
    return entries


def demo_statement(invoices: Sequence[Invoice], today: date | None = None) -> bytes:
    today = today or date.today()
    return build_camt053(demo_entries(invoices, today), opening=Decimal("5000.00"),
                         statement_id=f"DEMO-{today.isoformat()}")
