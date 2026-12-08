"""CAMT.053 (ISO 20022 bank-to-customer statement) reader.

Reads every `Stmt` of a file, independent of the schema version (camt.053.001.02 up to .13 share the parts
used here; where they differ, both forms are read). Only booked entries count; the balance check of ADR-3 is
applied to every statement before anything is returned.

XML safety: the standard library parser with expat >= 2.4.1 does not expand entities into a billion laughs
and never fetches external entities; on top of that a document with a DTD is refused, since CAMT never has one.
"""
from __future__ import annotations

import hashlib
import pyexpat
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..models import SourceFormat, Statement, Transaction
from ..money import MoneyError, parse_decimal
from .balance import StatementRejected, require_balance

NAMESPACE_PREFIX = "urn:iso:std:iso:20022:tech:xsd:camt.053.001."
MAX_BYTES = 50 * 1024 * 1024
if pyexpat.version_info < (2, 4, 1):  # pragma: no cover - every supported Python bundles a newer expat
    raise ImportError("expat >= 2.4.1 is required to read untrusted XML safely")


@dataclass
class ParsedStatement:
    statement: Statement
    transactions: list[Transaction]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element | None, *path: str) -> ET.Element | None:
    """Follow a path of local names (namespace ignored); None when any step is missing."""
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c.tag) == name), None)
    return el


def _children(el: ET.Element | None, name: str) -> list[ET.Element]:
    return [] if el is None else [c for c in el if _local(c.tag) == name]


def _text(el: ET.Element | None, *path: str) -> str:
    found = _child(el, *path) if path else el
    return (found.text or "").strip() if found is not None else ""


def _iso_date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError as exc:
        raise StatementRejected(f"invalid date {raw!r}") from exc


def _date(el: ET.Element | None) -> date | None:
    """`<Dt>` or `<DtTm>` below `el`."""
    return _iso_date(_text(el, "Dt") or _text(el, "DtTm")[:10])


def _signed(amount_el: ET.Element | None, indicator: str, where: str) -> tuple[Decimal, str]:
    if amount_el is None:
        raise StatementRejected(f"{where}: amount missing")
    try:
        value = parse_decimal(amount_el.text or "")
    except MoneyError as exc:
        raise StatementRejected(f"{where}: {exc}") from exc
    if indicator not in ("CRDT", "DBIT"):
        raise StatementRejected(f"{where}: credit/debit indicator {indicator!r}")
    return (value if indicator == "CRDT" else -value), amount_el.get("Ccy", "")


def _party(tx: ET.Element, role: str) -> tuple[str, str]:
    """(name, IBAN) of the debtor or creditor; v02 has `Dbtr/Nm`, v08 and later `Dbtr/Pty/Nm`."""
    parties = _child(tx, "RltdPties")
    name = _text(parties, role, "Nm") or _text(parties, role, "Pty", "Nm")
    iban = _text(parties, f"{role}Acct", "Id", "IBAN")
    return name, iban


def _remittance(tx: ET.Element | None, entry: ET.Element) -> str:
    rmt = _child(tx, "RmtInf")
    parts = [(u.text or "").strip() for u in _children(rmt, "Ustrd")]
    for strd in _children(rmt, "Strd"):
        parts.append(_text(strd, "CdtrRefInf", "Ref"))
        parts += [_text(r, "Nb") for r in _children(strd, "RfrdDocInf")]
    parts += [_text(tx, "AddtlTxInf"), _text(entry, "AddtlNtryInf")]
    seen, out = set(), []
    for p in (" ".join(p.split()) for p in parts):
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return " | ".join(out)


def _reference(tx: ET.Element | None, entry: ET.Element, part: int) -> str:
    """The bank's reference of a transaction; for a part of a split batch entry only its own reference.

    The parts of one batch share date and often amount; an entry-level reference on each of them would make
    them look like duplicates of each other (the store's dedup key), and all but one would be dropped."""
    own = _text(tx, "Refs", "AcctSvcrRef") if tx is not None else ""
    if own or part:
        return own
    return _text(entry, "AcctSvcrRef") or _text(entry, "NtryRef")


def _booked(entry: ET.Element) -> bool:
    status = _text(entry, "Sts", "Cd") or _text(entry, "Sts")
    return status in ("BOOK", "")


def _entry_transactions(entry: ET.Element, account_ccy: str, where: str) -> tuple[Decimal, list[Transaction]]:
    """The signed entry amount (for the balance check) and its transactions.

    A batch entry with several transaction details is split into one transaction per detail when the details
    carry amounts that add up to the entry; otherwise the entry stays one transaction."""
    amount, ccy = _signed(_child(entry, "Amt"), _text(entry, "CdtDbtInd"), where)
    if _text(entry, "RvslInd").lower() == "true":
        # A reversal books the opposite of what its indicator says in some banks; refuse rather than guess.
        raise StatementRejected(f"{where}: reversal entries are not supported yet")
    booking, value = _date(_child(entry, "BookgDt")), _date(_child(entry, "ValDt"))
    if booking is None:
        raise StatementRejected(f"{where}: booking date missing")
    details = [tx for nd in _children(entry, "NtryDtls") for tx in _children(nd, "TxDtls")]

    def make(tx: ET.Element | None, tx_amount: Decimal, part: int = 0) -> Transaction:
        role = "Cdtr" if tx_amount < 0 else "Dbtr"   # money out: who received it; money in: who sent it
        name, iban = _party(tx, role) if tx is not None else ("", "")
        return Transaction(
            booking_date=booking, value_date=value, amount=tx_amount, currency=ccy or account_ccy,
            counterparty_name=name, counterparty_iban=iban, remittance=_remittance(tx, entry),
            end_to_end_id=_text(tx, "Refs", "EndToEndId") if tx is not None else "",
            bank_reference=_reference(tx, entry, part))

    if len(details) > 1:
        split = []
        for n, tx in enumerate(details, 1):
            # v08 and later: `TxDtls/Amt`; v02: `TxDtls/AmtDtls/TxAmt/Amt`. (No `or`: an Element without
            # children is falsy.)
            amt_el = _child(tx, "Amt")
            if amt_el is None:
                amt_el = _child(tx, "AmtDtls", "TxAmt", "Amt")
            if amt_el is None:
                split = []
                break
            ind = _text(tx, "CdtDbtInd") or _text(entry, "CdtDbtInd")
            split.append(make(tx, _signed(amt_el, ind, f"{where}, detail {n}")[0], n))
        if split and sum(t.amount for t in split) == amount:
            return amount, split
    return amount, [make(details[0] if details else None, amount)]


def _balance(stmt: ET.Element, codes: tuple[str, ...], where: str) -> Decimal | None:
    for code in codes:
        for bal in _children(stmt, "Bal"):
            if _text(bal, "Tp", "CdOrPrtry", "Cd") == code:
                return _signed(_child(bal, "Amt"), _text(bal, "CdtDbtInd"), f"{where}, balance {code}")[0]
    return None


def parse(data: bytes, source_name: str = "statement.xml") -> list[ParsedStatement]:
    """Every statement of a CAMT.053 file, each with its transactions, balance-checked.

    Raises `StatementRejected` for anything that is not a well-formed, balanced CAMT.053 statement."""
    if len(data) > MAX_BYTES:
        raise StatementRejected(f"{source_name}: file larger than {MAX_BYTES // (1024 * 1024)} MiB")
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise StatementRejected(f"{source_name}: XML with a DTD or entities is not a CAMT statement")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise StatementRejected(f"{source_name}: not well-formed XML ({exc})") from exc
    ns = root.tag[1:].split("}", 1)[0] if root.tag.startswith("{") else ""
    if not ns.startswith(NAMESPACE_PREFIX) or _local(root.tag) != "Document":
        raise StatementRejected(f"{source_name}: not a CAMT.053 document (namespace {ns or 'none'!r})")
    statements = _children(_child(root, "BkToCstmrStmt"), "Stmt")
    if not statements:
        raise StatementRejected(f"{source_name}: no statement in the file")

    try:
        return _statements(statements, hashlib.sha256(data).hexdigest(), source_name)
    except ValueError as exc:   # a malformed date or number deep inside
        if isinstance(exc, StatementRejected):
            raise
        raise StatementRejected(f"{source_name}: {exc}") from exc


def _statements(statements: list[ET.Element], sha: str, source_name: str) -> list[ParsedStatement]:
    result = []
    for n, stmt in enumerate(statements, 1):
        where = f"{source_name}, statement {n}"
        iban = _text(stmt, "Acct", "Id", "IBAN")
        opening = _balance(stmt, ("OPBD", "PRCD"), where)
        closing = _balance(stmt, ("CLBD",), where)
        if not iban or opening is None or closing is None:
            raise StatementRejected(f"{where}: account IBAN, opening (OPBD/PRCD) or closing (CLBD) balance missing")
        ccy = _text(stmt, "Acct", "Ccy") or (_child(_children(stmt, "Bal")[0], "Amt").get("Ccy", ""))
        transactions = []
        for m, entry in enumerate(_children(stmt, "Ntry"), 1):
            if _booked(entry):
                transactions += _entry_transactions(entry, ccy, f"{where}, entry {m}")[1]
        period = _child(stmt, "FrToDt")
        statement = Statement(
            account_iban=iban, currency=ccy, opening_balance=opening, closing_balance=closing,
            source_format=SourceFormat.CAMT053, source_name=source_name,
            # One file may hold several statements; each needs its own identity in the store.
            source_sha256=sha if len(statements) == 1 else hashlib.sha256(f"{sha}:{n}".encode()).hexdigest(),
            period_start=_date_from(period, "FrDtTm"), period_end=_date_from(period, "ToDtTm"),
            bank_statement_id=_text(stmt, "ElctrncSeqNb") or _text(stmt, "Id"))
        require_balance(statement, transactions)
        result.append(ParsedStatement(statement, transactions))
    return result


def _date_from(el: ET.Element | None, name: str) -> date | None:
    return _iso_date(_text(el, name)[:10])
