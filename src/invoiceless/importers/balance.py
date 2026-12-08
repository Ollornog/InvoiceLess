"""The balance check: the hard gate for every statement reader (ADR-3).

Opening balance plus the sum of all booked transactions must equal the closing balance, to the cent. A
statement that fails is not imported at all.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from ..models import Statement, Transaction
from ..money import format_amount


@dataclass(frozen=True)
class BalanceResult:
    expected: Decimal     # closing balance the statement states
    computed: Decimal     # opening balance + sum of the transactions

    @property
    def ok(self) -> bool:
        return self.expected == self.computed

    @property
    def difference(self) -> Decimal:
        return self.computed - self.expected

    def explain(self) -> str:
        if self.ok:
            return f"balances add up: closing balance {format_amount(self.expected)}"
        return (f"balances do not add up: opening balance plus transactions is {format_amount(self.computed)}, "
                f"the statement says {format_amount(self.expected)} (difference {format_amount(self.difference)})")


class StatementRejected(ValueError):
    """A statement that must not be imported; the message says why."""


def check_balance(statement: Statement, transactions: Sequence[Transaction]) -> BalanceResult:
    computed = statement.opening_balance + sum((t.amount for t in transactions), Decimal(0))
    return BalanceResult(expected=statement.closing_balance, computed=computed)


def require_balance(statement: Statement, transactions: Sequence[Transaction]) -> BalanceResult:
    """`check_balance`, raising `StatementRejected` when the balances do not add up or currencies differ."""
    foreign = sorted({t.currency for t in transactions if t.currency != statement.currency})
    if foreign:
        raise StatementRejected(f"statement {statement.source_name!r}: transactions in {', '.join(foreign)}, "
                                f"account currency {statement.currency}")
    result = check_balance(statement, transactions)
    if not result.ok:
        raise StatementRejected(f"statement {statement.source_name!r}: {result.explain()}")
    return result
