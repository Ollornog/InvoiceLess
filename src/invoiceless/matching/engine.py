"""Score open invoices against a transaction and explain every score.

Rule-based and explainable on purpose (no learning yet): every point comes from a named reason, and the score
is the sum of the reasons' points. The engine only suggests; a person confirms.

Reasons and their default points:

    amount_exact     40   invoice amount equals the paid amount
    amount_close     15   within `close_tolerance` (cash discount, bank charges); detail names the difference
    sum_exact        40   several invoices add up to the paid amount (collective transfer)
    invoice_number   40   the invoice number appears in the remittance text (per invoice in a group)
    iban             30   counterparty IBAN equals the IBAN on the invoice
    name_strong      20   counterparty name and correspondent are (nearly) the same
    name_weak        10   counterparty name and correspondent are similar
    date_window       5   invoice dated within `days_before` before to `days_after` after the booking
    date_outside    -15   invoice dated outside that window

A single invoice is only suggested with an amount reason or its invoice number in the text; IBAN, name and date
only strengthen a suggestion (the same supplier with another amount is a different invoice). An invoice that
matches on the amount alone is only suggested when no other open invoice has that amount.
"""
from __future__ import annotations

import difflib
import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from ..models import Invoice, Reason, Suggestion, Transaction
from ..money import format_amount

# Legal forms and filler words that say nothing about who the party is.
_NOISE = {"gmbh", "ag", "kg", "og", "eu", "ltd", "limited", "inc", "llc", "co", "und", "and", "mbh", "gesmbh",
          "se", "sa", "sarl", "srl", "bv", "nv", "plc", "the", "der", "die", "das", "e", "u", "k"}


@dataclass(frozen=True)
class Weights:
    amount_exact: int = 40
    amount_close: int = 15
    sum_exact: int = 40
    invoice_number: int = 40
    iban: int = 30
    name_strong: int = 20
    name_weak: int = 10
    date_window: int = 5
    date_outside: int = -15


@dataclass(frozen=True)
class EngineConfig:
    weights: Weights = Weights()
    close_tolerance: Decimal = Decimal("0.03")   # 3 %: typical cash discount
    days_before: int = 120                        # invoice dated up to this many days before the payment
    days_after: int = 30                          # ... or after it (prepayment, invoice sent later)
    min_score: int = 25
    max_suggestions: int = 5
    max_group_size: int = 4                       # collective transfer: up to this many invoices
    max_group_pool: int = 14                      # invoices with a signal considered for groups


def normalize_reference(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.casefold())


def _name_tokens(name: str) -> str:
    words = re.findall(r"[0-9a-zäöüß]+", name.casefold())
    return " ".join(w for w in words if w not in _NOISE)


def name_similarity(a: str, b: str) -> float:
    """0..1; legal forms ignored, a name contained in the other counts as a match."""
    a, b = _name_tokens(a), _name_tokens(b)
    if not a or not b:
        return 0.0
    if len(min(a, b, key=len)) >= 4 and (a in b or b in a):
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def number_in_text(number: str, remittance: str) -> bool:
    """The invoice number appears in the remittance text, ignoring spaces, dashes and case.

    A number needs at least four characters and one digit; a shorter one (e.g. "12") would be found by chance."""
    ref = normalize_reference(number)
    return len(ref) >= 4 and any(c.isdigit() for c in ref) and ref in normalize_reference(remittance)


class Engine:
    def __init__(self, config: EngineConfig | None = None) -> None:
        self.config = config or EngineConfig()

    # ------------------------------------------------------------------ signals of one invoice

    def _signals(self, tx: Transaction, inv: Invoice) -> list[Reason]:
        """Reasons that do not depend on the amount: number, IBAN, name, date."""
        w, out = self.config.weights, []
        if inv.invoice_number and number_in_text(inv.invoice_number, tx.remittance):
            out.append(Reason("invoice_number", w.invoice_number, inv.invoice_number))
        if inv.iban and tx.counterparty_iban and inv.iban == tx.counterparty_iban:
            out.append(Reason("iban", w.iban, inv.iban))
        sim = name_similarity(tx.counterparty_name, inv.correspondent)
        if sim >= 0.85:
            out.append(Reason("name_strong", w.name_strong, f"{inv.correspondent} ({sim:.0%})"))
        elif sim >= 0.6:
            out.append(Reason("name_weak", w.name_weak, f"{inv.correspondent} ({sim:.0%})"))
        return out

    def _date_reason(self, tx: Transaction, inv: Invoice) -> Reason | None:
        if inv.created is None:
            return None
        w = self.config.weights
        delta = (tx.booking_date - inv.created).days   # positive: invoice before the payment
        if -self.config.days_after <= delta <= self.config.days_before:
            return Reason("date_window", w.date_window, f"{inv.created.isoformat()} ({delta:+d} days)")
        return Reason("date_outside", w.date_outside, f"{inv.created.isoformat()} ({delta:+d} days)")

    def _amount_reason(self, paid: Decimal, inv: Invoice) -> Reason | None:
        if inv.amount is None or inv.amount <= 0:
            return None
        w = self.config.weights
        if inv.amount == paid:
            return Reason("amount_exact", w.amount_exact, format_amount(paid))
        diff = paid - inv.amount
        if abs(diff) <= inv.amount * self.config.close_tolerance:
            share = abs(diff) / inv.amount * 100
            return Reason("amount_close", w.amount_close,
                          f"{format_amount(inv.amount)}, difference {format_amount(diff)} ({share:.1f} %)")
        return None

    # ------------------------------------------------------------------ suggestions

    def suggest(self, tx: Transaction, invoices: Sequence[Invoice]) -> list[Suggestion]:
        """Ranked suggestions for one transaction (best first), each with its reasons."""
        if tx.id is None:
            raise ValueError("the transaction must be stored before suggestions are made")
        paid = abs(tx.amount)
        currency_ok = [i for i in invoices if not i.currency or not tx.currency or i.currency == tx.currency]
        exact_amount = [i for i in currency_ok if i.amount == paid]
        singles: list[Suggestion] = []
        signals: dict[int, list[Reason]] = {}

        for inv in currency_ok:
            sig = self._signals(tx, inv)
            signals[inv.document_id] = sig
            amount = self._amount_reason(paid, inv)
            if amount is None and not any(r.code == "invoice_number" for r in sig):
                continue
            if amount is not None and amount.code == "amount_exact" and not sig and len(exact_amount) > 1:
                continue   # amount alone, and not unique: a coin toss, not a suggestion
            reasons = [r for r in (amount, *sig, self._date_reason(tx, inv)) if r is not None]
            singles.append(Suggestion(tx.id, (inv.document_id,), sum(r.points for r in reasons), tuple(reasons)))

        groups = self._groups(tx, paid, currency_ok, signals) if not exact_amount else []
        ranked = [s for s in singles + groups if s.score >= self.config.min_score]
        ranked.sort(key=lambda s: (-s.score, len(s.document_ids), s.document_ids))
        return ranked[:self.config.max_suggestions]

    def _groups(self, tx: Transaction, paid: Decimal, invoices: Sequence[Invoice],
                signals: dict[int, list[Reason]]) -> list[Suggestion]:
        """Collective transfer: 2..max_group_size invoices with a signal whose amounts add up exactly."""
        pool = [i for i in invoices if signals.get(i.document_id) and i.amount is not None and 0 < i.amount < paid]
        pool.sort(key=lambda i: (-sum(r.points for r in signals[i.document_id]), i.document_id))
        pool = pool[:self.config.max_group_pool]
        w, out = self.config.weights, []
        for size in range(2, self.config.max_group_size + 1):
            for combo in itertools.combinations(pool, size):
                if sum(i.amount for i in combo) != paid:
                    continue
                reasons = [Reason("sum_exact", w.sum_exact,
                                  f"{size} invoices add up to {format_amount(paid)}")]
                for inv in combo:
                    reasons += [Reason(r.code, r.points, f"#{inv.document_id}: {r.detail}")
                                for r in signals[inv.document_id]]
                # A group scores like a single invoice: the sum plus the average signal strength of its members,
                # so a group of four weak hints does not outrank one invoice with a strong reference.
                signal_points = sum(r.points for r in reasons[1:]) // size
                score = w.sum_exact + signal_points
                out.append(Suggestion(tx.id, tuple(i.document_id for i in combo), score, tuple(reasons)))
        return out
