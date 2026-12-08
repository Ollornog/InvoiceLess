"""The domain: statements, transactions, invoices, suggestions and allocations.

Plain dataclasses without storage or HTTP. Amounts are `Decimal`; a transaction amount is signed from the
account's point of view: positive is money in (credit), negative is money out (debit).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from .money import format_amount


class TransactionState(StrEnum):
    OPEN = "open"                            # no decision yet
    ALLOCATED = "allocated"                  # confirmed against one or more invoices
    RECEIPT_MISSING = "receipt_missing"      # needs a document that has not arrived yet
    NO_RECEIPT_NEEDED = "no_receipt_needed"  # bank fee, own transfer, tax payment ...


class SuggestionState(StrEnum):
    PROPOSED = "proposed"
    REJECTED = "rejected"     # remembered, so the same suggestion does not come back
    CONFIRMED = "confirmed"


class SourceFormat(StrEnum):
    CAMT053 = "camt053"
    CSV = "csv"
    PDF = "pdf"


def normalize_iban(iban: str) -> str:
    """IBAN without spaces, upper case; empty stays empty."""
    return "".join(iban.split()).upper()


@dataclass
class Statement:
    """One bank statement of one account: its balances frame the transactions it contains."""

    account_iban: str
    currency: str
    opening_balance: Decimal
    closing_balance: Decimal
    source_format: SourceFormat
    source_name: str
    source_sha256: str
    period_start: date | None = None
    period_end: date | None = None
    bank_statement_id: str = ""              # the bank's own id or sequence number, if any
    paperless_document_id: int | None = None  # the statement as a Paperless document, link target
    imported_at: datetime | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        self.account_iban = normalize_iban(self.account_iban)


@dataclass
class Transaction:
    """One booked entry of a statement."""

    booking_date: date
    amount: Decimal
    currency: str
    counterparty_name: str = ""
    counterparty_iban: str = ""
    remittance: str = ""                    # unstructured remittance text plus structured references
    end_to_end_id: str = ""
    bank_reference: str = ""                # the bank's entry reference, if any
    value_date: date | None = None
    state: TransactionState = TransactionState.OPEN
    statement_id: int | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        self.counterparty_iban = normalize_iban(self.counterparty_iban)

    def dedup_key(self, account_iban: str) -> str:
        """The same booking seen in two overlapping statements has the same key.

        An end-to-end id or bank reference identifies the entry where the bank provides one; otherwise date,
        amount, counterparty and remittance text have to do. "NOTPROVIDED" is the CAMT placeholder for a
        missing end-to-end id and identifies nothing."""
        ref = self.bank_reference or (self.end_to_end_id if self.end_to_end_id != "NOTPROVIDED" else "")
        parts = [normalize_iban(account_iban), self.booking_date.isoformat(), format_amount(self.amount),
                 self.currency, ref]
        if not ref:
            parts += [self.counterparty_iban, self.counterparty_name, " ".join(self.remittance.split())]
        return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Invoice:
    """An open invoice as read from Paperless; the matching works on these, nothing is stored."""

    document_id: int
    title: str
    amount: Decimal | None
    currency: str = ""
    invoice_number: str = ""
    iban: str = ""
    correspondent: str = ""
    created: date | None = None
    tags: frozenset[int] = frozenset()


@dataclass(frozen=True)
class Reason:
    """One reason behind a score: a stable code, its points and a readable detail."""

    code: str
    points: int
    detail: str = ""


@dataclass
class Suggestion:
    """One or more invoices proposed for one transaction, with the score and its reasons."""

    transaction_id: int
    document_ids: tuple[int, ...]
    score: int
    reasons: tuple[Reason, ...] = ()
    state: SuggestionState = SuggestionState.PROPOSED
    id: int | None = None

    def __post_init__(self) -> None:
        # One set of documents is one suggestion, whatever the order they were found in.
        self.document_ids = tuple(sorted(set(self.document_ids)))


@dataclass
class Allocation:
    """A confirmed share of a transaction paid to one invoice (several allocations for a collective payment)."""

    transaction_id: int
    document_id: int
    amount: Decimal
    confirmed_at: datetime
    confirmed_by: str = ""
    written_at: datetime | None = None      # when Paperless was updated; None = still to write
    id: int | None = None


@dataclass
class ImportResult:
    """What a statement import did: the stored statement and how many transactions were new or known."""

    statement_id: int
    inserted: int
    duplicates: int
    duplicate_keys: list[str] = field(default_factory=list)
