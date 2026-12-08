"""SQLite store for statements, transactions, suggestions and allocations.

Plain `sqlite3`, no ORM: four tables, a schema version in `PRAGMA user_version`. Amounts are stored as text
(`Decimal` round-trips exactly), dates as ISO text, reasons as JSON.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from .models import (
    Allocation,
    ImportResult,
    Reason,
    SourceFormat,
    Statement,
    Suggestion,
    SuggestionState,
    Transaction,
    TransactionState,
)
from .money import format_amount

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE statements (
    id INTEGER PRIMARY KEY,
    account_iban TEXT NOT NULL,
    currency TEXT NOT NULL,
    opening_balance TEXT NOT NULL,
    closing_balance TEXT NOT NULL,
    period_start TEXT,
    period_end TEXT,
    bank_statement_id TEXT NOT NULL DEFAULT '',
    source_format TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_sha256 TEXT NOT NULL UNIQUE,
    paperless_document_id INTEGER,
    imported_at TEXT NOT NULL
);
CREATE TABLE transactions (
    id INTEGER PRIMARY KEY,
    statement_id INTEGER NOT NULL REFERENCES statements(id) ON DELETE CASCADE,
    dedup_key TEXT NOT NULL UNIQUE,
    booking_date TEXT NOT NULL,
    value_date TEXT,
    amount TEXT NOT NULL,
    currency TEXT NOT NULL,
    counterparty_name TEXT NOT NULL DEFAULT '',
    counterparty_iban TEXT NOT NULL DEFAULT '',
    remittance TEXT NOT NULL DEFAULT '',
    end_to_end_id TEXT NOT NULL DEFAULT '',
    bank_reference TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'open'
);
CREATE INDEX transactions_state ON transactions(state);
CREATE TABLE suggestions (
    id INTEGER PRIMARY KEY,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    document_ids TEXT NOT NULL,
    score INTEGER NOT NULL,
    reasons TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'proposed',
    UNIQUE (transaction_id, document_ids)
);
CREATE TABLE allocations (
    id INTEGER PRIMARY KEY,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    document_id INTEGER NOT NULL,
    amount TEXT NOT NULL,
    confirmed_at TEXT NOT NULL,
    confirmed_by TEXT NOT NULL DEFAULT '',
    written_at TEXT,
    UNIQUE (transaction_id, document_id)
);
"""


class StoreError(Exception):
    """The store refuses an operation (unknown id, wrong state, duplicate statement)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _ids_text(document_ids: Sequence[int]) -> str:
    return ",".join(str(i) for i in sorted(set(document_ids)))


def _ids(text: str) -> tuple[int, ...]:
    return tuple(int(i) for i in text.split(",") if i)


class Store:
    """One SQLite file. Use as a context manager or call `close()`."""

    def __init__(self, path: str | Path, *, shared: bool = False) -> None:
        """`shared=True` lets several threads use the connection; the caller must serialize the calls."""
        self.path = str(path)
        self.db = sqlite3.connect(self.path, check_same_thread=not shared)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self.db.close()

    def _migrate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        if version != 0:
            raise StoreError(f"database schema {version} is not supported (expected {SCHEMA_VERSION})")
        with self.db:
            self.db.executescript(_SCHEMA)
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    # ------------------------------------------------------------------ statements and transactions

    def add_statement(self, statement: Statement, transactions: Iterable[Transaction]) -> ImportResult:
        """Store a statement and its transactions in one go.

        A file imported twice (same SHA-256) is refused. A transaction already known from an overlapping
        statement is skipped and counted as duplicate; the rest is stored. Two bookings that look the same
        inside one statement (two equal purchases on one day) are both kept: the n-th occurrence gets the
        suffix "#n" on its key, which an overlapping statement with the same bookings reproduces."""
        imported_at = statement.imported_at or _now()
        inserted, duplicates, seen = 0, [], {}
        try:
            with self.db:
                cur = self.db.execute(
                    "INSERT INTO statements (account_iban, currency, opening_balance, closing_balance, period_start,"
                    " period_end, bank_statement_id, source_format, source_name, source_sha256,"
                    " paperless_document_id, imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (statement.account_iban, statement.currency, format_amount(statement.opening_balance),
                     format_amount(statement.closing_balance), _iso(statement.period_start),
                     _iso(statement.period_end), statement.bank_statement_id, str(statement.source_format),
                     statement.source_name, statement.source_sha256, statement.paperless_document_id,
                     _iso(imported_at)))
                statement_id = cur.lastrowid
                for tx in transactions:
                    key = tx.dedup_key(statement.account_iban)
                    seen[key] = seen.get(key, 0) + 1
                    if seen[key] > 1:
                        key = f"{key}#{seen[key]}"
                    cur = self.db.execute(
                        "INSERT OR IGNORE INTO transactions (statement_id, dedup_key, booking_date, value_date, amount,"
                        " currency, counterparty_name, counterparty_iban, remittance, end_to_end_id, bank_reference,"
                        " state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (statement_id, key, _iso(tx.booking_date), _iso(tx.value_date), format_amount(tx.amount),
                         tx.currency, tx.counterparty_name, tx.counterparty_iban, tx.remittance, tx.end_to_end_id,
                         tx.bank_reference, str(tx.state)))
                    if cur.rowcount == 1:
                        inserted += 1
                    else:
                        duplicates.append(key)
        except sqlite3.IntegrityError as exc:
            if "source_sha256" in str(exc):
                raise StoreError(f"statement {statement.source_name!r} was already imported") from exc
            raise
        statement.id, statement.imported_at = statement_id, imported_at
        return ImportResult(statement_id, inserted, len(duplicates), duplicates)

    def get_statement(self, statement_id: int) -> Statement:
        row = self.db.execute("SELECT * FROM statements WHERE id = ?", (statement_id,)).fetchone()
        if row is None:
            raise StoreError(f"no statement {statement_id}")
        return Statement(
            account_iban=row["account_iban"], currency=row["currency"],
            opening_balance=Decimal(row["opening_balance"]), closing_balance=Decimal(row["closing_balance"]),
            source_format=SourceFormat(row["source_format"]), source_name=row["source_name"],
            source_sha256=row["source_sha256"], period_start=_date(row["period_start"]),
            period_end=_date(row["period_end"]), bank_statement_id=row["bank_statement_id"],
            paperless_document_id=row["paperless_document_id"], imported_at=_datetime(row["imported_at"]),
            id=row["id"])

    def statement_ids(self) -> list[int]:
        """All statements, newest import first."""
        return [r[0] for r in self.db.execute("SELECT id FROM statements ORDER BY imported_at DESC, id DESC")]

    def set_statement_document(self, statement_id: int, document_id: int | None) -> None:
        """Link the statement to its Paperless document (the target of confirmed matches)."""
        with self.db:
            cur = self.db.execute("UPDATE statements SET paperless_document_id = ? WHERE id = ?",
                                  (document_id, statement_id))
        if cur.rowcount != 1:
            raise StoreError(f"no statement {statement_id}")

    @staticmethod
    def _transaction(row: sqlite3.Row) -> Transaction:
        return Transaction(
            booking_date=date.fromisoformat(row["booking_date"]), amount=Decimal(row["amount"]),
            currency=row["currency"], counterparty_name=row["counterparty_name"],
            counterparty_iban=row["counterparty_iban"], remittance=row["remittance"],
            end_to_end_id=row["end_to_end_id"], bank_reference=row["bank_reference"],
            value_date=_date(row["value_date"]), state=TransactionState(row["state"]),
            statement_id=row["statement_id"], id=row["id"])

    def get_transaction(self, transaction_id: int) -> Transaction:
        row = self.db.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,)).fetchone()
        if row is None:
            raise StoreError(f"no transaction {transaction_id}")
        return self._transaction(row)

    def transactions(self, *, state: TransactionState | None = None,
                     statement_id: int | None = None) -> list[Transaction]:
        """Transactions in booking order, optionally only one state or one statement."""
        sql, args = "SELECT * FROM transactions WHERE 1=1", []
        if state is not None:
            sql += " AND state = ?"
            args.append(str(state))
        if statement_id is not None:
            sql += " AND statement_id = ?"
            args.append(statement_id)
        sql += " ORDER BY booking_date, id"
        return [self._transaction(r) for r in self.db.execute(sql, args)]

    def set_transaction_state(self, transaction_id: int, state: TransactionState) -> None:
        """Mark a transaction (receipt missing, no receipt needed, back to open).

        ALLOCATED is only reached through `confirm`; leaving it would orphan the written allocations."""
        if state is TransactionState.ALLOCATED:
            raise StoreError("a transaction becomes allocated only through a confirmation")
        current = self.get_transaction(transaction_id).state
        if current is TransactionState.ALLOCATED:
            raise StoreError(f"transaction {transaction_id} is allocated; its allocations decide its state")
        with self.db:
            self.db.execute("UPDATE transactions SET state = ? WHERE id = ?", (str(state), transaction_id))

    # ------------------------------------------------------------------ suggestions

    def replace_suggestions(self, transaction_id: int, suggestions: Iterable[Suggestion]) -> list[Suggestion]:
        """Replace the proposed suggestions of a transaction with a fresh set.

        Rejected suggestions stay and are not proposed again: a new suggestion for exactly the same documents
        hits the UNIQUE (transaction_id, document_ids) row of the rejection and is dropped. Returns what was
        stored."""
        self.get_transaction(transaction_id)
        stored = []
        with self.db:
            self.db.execute("DELETE FROM suggestions WHERE transaction_id = ? AND state = ?",
                            (transaction_id, str(SuggestionState.PROPOSED)))
            for s in suggestions:
                if s.transaction_id != transaction_id:
                    raise StoreError(f"suggestion for transaction {s.transaction_id} given to {transaction_id}")
                cur = self.db.execute(
                    "INSERT OR IGNORE INTO suggestions (transaction_id, document_ids, score, reasons, state)"
                    " VALUES (?,?,?,?,?)",
                    (transaction_id, _ids_text(s.document_ids), s.score,
                     json.dumps([[r.code, r.points, r.detail] for r in s.reasons]), str(SuggestionState.PROPOSED)))
                if cur.rowcount == 1:
                    s.id, s.state = cur.lastrowid, SuggestionState.PROPOSED
                    stored.append(s)
        return stored

    @staticmethod
    def _suggestion(row: sqlite3.Row) -> Suggestion:
        return Suggestion(
            transaction_id=row["transaction_id"], document_ids=_ids(row["document_ids"]), score=row["score"],
            reasons=tuple(Reason(c, p, d) for c, p, d in json.loads(row["reasons"])),
            state=SuggestionState(row["state"]), id=row["id"])

    def suggestions(self, transaction_id: int, *, include_rejected: bool = False) -> list[Suggestion]:
        """Suggestions of a transaction, best score first."""
        sql, args = "SELECT * FROM suggestions WHERE transaction_id = ?", [transaction_id]
        if not include_rejected:
            sql += " AND state != ?"
            args.append(str(SuggestionState.REJECTED))
        sql += " ORDER BY score DESC, id"
        return [self._suggestion(r) for r in self.db.execute(sql, args)]

    def reject_suggestion(self, suggestion_id: int) -> None:
        with self.db:
            cur = self.db.execute("UPDATE suggestions SET state = ? WHERE id = ? AND state = ?",
                                  (str(SuggestionState.REJECTED), suggestion_id, str(SuggestionState.PROPOSED)))
        if cur.rowcount != 1:
            raise StoreError(f"no proposed suggestion {suggestion_id}")

    def rejected_document_sets(self, transaction_id: int) -> set[tuple[int, ...]]:
        rows = self.db.execute("SELECT document_ids FROM suggestions WHERE transaction_id = ? AND state = ?",
                               (transaction_id, str(SuggestionState.REJECTED)))
        return {_ids(r["document_ids"]) for r in rows}

    # ------------------------------------------------------------------ allocations

    def confirm(self, transaction_id: int, shares: Sequence[tuple[int, Decimal]], *,
                confirmed_by: str = "", suggestion_id: int | None = None) -> list[Allocation]:
        """Confirm a transaction against one or more invoices: (document id, amount) per invoice.

        The shares must add up to the transaction amount (money out is negative, the shares are its absolute
        value). The transaction becomes ALLOCATED; the allocations wait for the Paperless write."""
        tx = self.get_transaction(transaction_id)
        if tx.state is TransactionState.ALLOCATED:
            raise StoreError(f"transaction {transaction_id} is already allocated")
        if not shares:
            raise StoreError("a confirmation needs at least one invoice")
        doc_ids = [d for d, _ in shares]
        if len(set(doc_ids)) != len(doc_ids):
            raise StoreError("an invoice appears twice in one confirmation")
        if any(a <= 0 for _, a in shares):
            raise StoreError("every share must be positive")
        total = sum((a for _, a in shares), Decimal(0))
        if total != abs(tx.amount):
            raise StoreError(f"shares add up to {format_amount(total)}, the transaction is "
                             f"{format_amount(abs(tx.amount))}")
        now = _now()
        allocations = []
        with self.db:
            for doc_id, amount in shares:
                cur = self.db.execute(
                    "INSERT INTO allocations (transaction_id, document_id, amount, confirmed_at, confirmed_by)"
                    " VALUES (?,?,?,?,?)", (transaction_id, doc_id, format_amount(amount), _iso(now), confirmed_by))
                allocations.append(Allocation(transaction_id, doc_id, amount, now, confirmed_by, None, cur.lastrowid))
            self.db.execute("UPDATE transactions SET state = ? WHERE id = ?",
                            (str(TransactionState.ALLOCATED), transaction_id))
            if suggestion_id is not None:
                cur = self.db.execute("UPDATE suggestions SET state = ? WHERE id = ? AND transaction_id = ?",
                                      (str(SuggestionState.CONFIRMED), suggestion_id, transaction_id))
                if cur.rowcount != 1:
                    raise StoreError(f"suggestion {suggestion_id} does not belong to transaction {transaction_id}")
        return allocations

    @staticmethod
    def _allocation(row: sqlite3.Row) -> Allocation:
        return Allocation(
            transaction_id=row["transaction_id"], document_id=row["document_id"], amount=Decimal(row["amount"]),
            confirmed_at=datetime.fromisoformat(row["confirmed_at"]), confirmed_by=row["confirmed_by"],
            written_at=_datetime(row["written_at"]), id=row["id"])

    def allocations(self, transaction_id: int) -> list[Allocation]:
        rows = self.db.execute("SELECT * FROM allocations WHERE transaction_id = ? ORDER BY id", (transaction_id,))
        return [self._allocation(r) for r in rows]

    def pending_writes(self) -> list[Allocation]:
        """Confirmed allocations that are not yet written to Paperless, oldest first."""
        rows = self.db.execute("SELECT * FROM allocations WHERE written_at IS NULL ORDER BY confirmed_at, id")
        return [self._allocation(r) for r in rows]

    def mark_written(self, allocation_id: int) -> None:
        with self.db:
            cur = self.db.execute("UPDATE allocations SET written_at = ? WHERE id = ? AND written_at IS NULL",
                                  (_iso(_now()), allocation_id))
        if cur.rowcount != 1:
            raise StoreError(f"no unwritten allocation {allocation_id}")
