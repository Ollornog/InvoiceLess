"""The use cases behind the web interface, without HTTP: import, suggest, confirm, write, receipts.

The web layer only translates requests into these calls and results into view models. Paperless is reached
through a `PaperlessClient` and a `ResolvedMapping`; with `dry_run` nothing is written to Paperless, the
allocations stay pending and `preview` shows what a write would change.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .config import Settings
from .demo import demo_statement
from .importers import camt053
from .importers.balance import StatementRejected
from .matching.engine import Engine
from .models import Allocation, ImportResult, Invoice, Suggestion, Transaction, TransactionState
from .paperless.client import PaperlessClient, PaperlessError
from .paperless.invoices import open_invoices, payment_patch, write_payment
from .paperless.mapping import ResolvedMapping, resolve
from .store import Store, StoreError

INVOICE_CACHE_SECONDS = 300


class ServiceError(Exception):
    """A use case cannot be carried out; the message is meant for the person using the interface."""


@dataclass
class ImportOutcome:
    results: list[ImportResult]
    suggested: int


@dataclass
class WriteOutcome:
    written: list[int] = field(default_factory=list)      # allocation ids written now
    unchanged: list[int] = field(default_factory=list)    # already so in Paperless
    failed: dict[int, str] = field(default_factory=dict)  # allocation id -> error


class Service:
    def __init__(self, settings: Settings, store: Store, client: PaperlessClient | None = None,
                 engine: Engine | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.settings = settings
        self.store = store
        self.client = client
        self.engine = engine or Engine()
        self._clock = clock
        self._mapping: ResolvedMapping | None = None
        self._invoices: dict[int, Invoice] = {}
        self._invoices_at: float | None = None

    # ------------------------------------------------------------------ Paperless

    def _need_client(self) -> PaperlessClient:
        if self.client is None:
            raise ServiceError("Paperless is not configured (PAPERLESS_URL, PAPERLESS_TOKEN)")
        return self.client

    @property
    def mapping(self) -> ResolvedMapping:
        if self._mapping is None:
            self._mapping = resolve(self._need_client(), self.settings.mapping)
        return self._mapping

    def invoices(self, *, refresh: bool = False) -> dict[int, Invoice]:
        """Open invoices by document id, cached for a few minutes (one list request per refresh)."""
        stale = self._invoices_at is None or self._clock() - self._invoices_at > INVOICE_CACHE_SECONDS
        if refresh or stale:
            found = open_invoices(self._need_client(), self.mapping, default_currency=self.settings.default_currency)
            self._invoices = {i.document_id: i for i in found}
            self._invoices_at = self._clock()
        return self._invoices

    def invoice(self, document_id: int) -> Invoice | None:
        return self._invoices.get(document_id)

    # ------------------------------------------------------------------ import

    def import_camt(self, data: bytes, name: str) -> ImportOutcome:
        try:
            parsed = camt053.parse(data, name)
        except StatementRejected as exc:
            raise ServiceError(str(exc)) from exc
        results = []
        for p in parsed:
            try:
                results.append(self.store.add_statement(p.statement, p.transactions))
            except StoreError as exc:
                raise ServiceError(str(exc)) from exc
        suggested = 0
        if self.client is not None:
            for r in results:
                suggested += self.refresh_suggestions(statement_id=r.statement_id)
        return ImportOutcome(results, suggested)

    def import_demo(self, today: date | None = None) -> ImportOutcome:
        if not self.settings.demo:
            raise ServiceError("the demo statement is switched off (demo = false)")
        invoices = list(self.invoices(refresh=True).values()) if self.client is not None else []
        day = today or date.today()
        stamp = time.strftime("%H%M%S")
        return self.import_camt(demo_statement(invoices, day), f"demo-{day.isoformat()}-{stamp}.xml")

    # ------------------------------------------------------------------ suggestions

    def refresh_suggestions(self, *, statement_id: int | None = None, transaction_id: int | None = None) -> int:
        """Recompute the suggestions of open transactions; returns how many suggestions were stored."""
        invoices = list(self.invoices(refresh=True).values())
        if transaction_id is not None:
            targets = [self.store.get_transaction(transaction_id)]
        else:
            targets = self.store.transactions(state=TransactionState.OPEN, statement_id=statement_id)
        stored = 0
        for tx in targets:
            if tx.state is TransactionState.OPEN:
                stored += len(self.store.replace_suggestions(tx.id, self.engine.suggest(tx, invoices)))
        return stored

    # ------------------------------------------------------------------ confirmation

    def _shares_for(self, tx: Transaction, suggestion: Suggestion) -> list[tuple[int, Decimal]]:
        paid = abs(tx.amount)
        if len(suggestion.document_ids) == 1:
            return [(suggestion.document_ids[0], paid)]
        invoices = [self.invoice(d) for d in suggestion.document_ids]
        if any(i is None or i.amount is None for i in invoices):
            raise ServiceError("an invoice of this suggestion is no longer open; refresh the suggestions")
        return [(i.document_id, i.amount) for i in invoices]

    def confirm_suggestion(self, transaction_id: int, suggestion_id: int, user: str) -> list[Allocation]:
        tx = self.store.get_transaction(transaction_id)
        suggestion = next((s for s in self.store.suggestions(transaction_id) if s.id == suggestion_id), None)
        if suggestion is None:
            raise ServiceError(f"suggestion {suggestion_id} is not open for this transaction")
        try:
            allocations = self.store.confirm(transaction_id, self._shares_for(tx, suggestion), confirmed_by=user,
                                             suggestion_id=suggestion_id)
        except StoreError as exc:
            raise ServiceError(str(exc)) from exc
        return allocations

    def confirm_manual(self, transaction_id: int, shares: Sequence[tuple[int, Decimal]], user: str) -> list[Allocation]:
        try:
            return self.store.confirm(transaction_id, shares, confirmed_by=user)
        except StoreError as exc:
            raise ServiceError(str(exc)) from exc

    # ------------------------------------------------------------------ Paperless writes

    def _write_args(self, allocation: Allocation) -> tuple[date, int | None]:
        tx = self.store.get_transaction(allocation.transaction_id)
        statement = self.store.get_statement(tx.statement_id)
        return tx.booking_date, statement.paperless_document_id

    def preview(self, allocation: Allocation) -> tuple[dict, dict | None]:
        """The document as it is and the PATCH a write would send (reads the document, writes nothing)."""
        paid_on, statement_doc = self._write_args(allocation)
        doc = self._need_client().get(f"documents/{allocation.document_id}/")
        return doc, payment_patch(doc, self.mapping, paid_on, statement_doc)

    def names(self) -> tuple[dict[int, str], dict[int, str]]:
        """Display names of the written fields and of the status tags, by id."""
        m, mc = self.mapping, self.settings.mapping
        fields = {m.field_ids[p]: str(mc.fields[p]) for p in ("paid_on", "statement_link") if p in m.field_ids}
        tags = {i: str(mc.tags[p]) for p, i in m.tag_ids.items()}
        return fields, tags

    def write_pending(self, allocation_ids: Sequence[int] | None = None) -> WriteOutcome:
        """Write confirmed allocations to Paperless; never in dry run. One failure does not stop the others."""
        if self.settings.dry_run:
            raise ServiceError("dry run is on: nothing is written to Paperless (dry_run = false to write)")
        outcome = WriteOutcome()
        for allocation in self.store.pending_writes():
            if allocation_ids is not None and allocation.id not in allocation_ids:
                continue
            paid_on, statement_doc = self._write_args(allocation)
            try:
                changed = write_payment(self._need_client(), self.mapping, allocation.document_id, paid_on,
                                        statement_doc)
            except PaperlessError as exc:
                outcome.failed[allocation.id] = str(exc)
                continue
            self.store.mark_written(allocation.id)
            (outcome.written if changed else outcome.unchanged).append(allocation.id)
        self._invoices_at = None   # paid invoices leave the open list
        return outcome

    # ------------------------------------------------------------------ receipts

    def mark(self, transaction_id: int, state: TransactionState) -> None:
        try:
            self.store.set_transaction_state(transaction_id, state)
        except StoreError as exc:
            raise ServiceError(str(exc)) from exc

    def mark_unmatched_missing(self, statement_id: int | None = None) -> int:
        """Every open transaction without a suggestion becomes "receipt missing"; returns how many."""
        count = 0
        for tx in self.store.transactions(state=TransactionState.OPEN, statement_id=statement_id):
            if not self.store.suggestions(tx.id):
                self.store.set_transaction_state(tx.id, TransactionState.RECEIPT_MISSING)
                count += 1
        return count
