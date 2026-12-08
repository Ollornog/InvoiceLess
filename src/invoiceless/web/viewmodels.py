"""View models: domain objects turned into ready-to-render fields. Templates only render, they never compute."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..models import Allocation, Invoice, Statement, Suggestion, Transaction, TransactionState
from ..money import CENT

STATE_VARIANT = {   # C22 badge variants; the text always says the state, colour is never the only signal
    TransactionState.OPEN: "outline",
    TransactionState.ALLOCATED: "success",
    TransactionState.RECEIPT_MISSING: "warning",
    TransactionState.NO_RECEIPT_NEEDED: "secondary",
}
STATE_ICON = {TransactionState.OPEN: "○", TransactionState.ALLOCATED: "✅",
              TransactionState.RECEIPT_MISSING: "❌", TransactionState.NO_RECEIPT_NEEDED: "–"}


def money(amount: Decimal | None, currency: str, lang: str, *, sign: bool = False) -> str:
    """1,234.56 EUR (en) or 1.234,56 EUR (de); `sign` puts a + before money coming in."""
    if amount is None:
        return "–"
    text = f"{amount.quantize(CENT):{'+' if sign else ''},.2f}"
    if lang == "de":
        text = text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return f"{text} {currency}".strip()


def day(value, lang: str) -> str:
    if value is None:
        return "–"
    return value.strftime("%d.%m.%Y") if lang == "de" else value.isoformat()


@dataclass
class TxRow:
    id: int
    date: str
    amount: str
    incoming: bool
    counterparty: str
    remittance: str
    state: str
    state_label: str
    state_variant: str
    state_icon: str
    href: str
    selected: bool


def tx_row(tx: Transaction, t: dict, lang: str, href: str, selected_id: int | None) -> TxRow:
    return TxRow(
        id=tx.id, date=day(tx.booking_date, lang), amount=money(tx.amount, tx.currency, lang, sign=True),
        incoming=tx.amount > 0, counterparty=tx.counterparty_name or "–", remittance=tx.remittance or "–",
        state=str(tx.state), state_label=t[f"state.{tx.state}"], state_variant=STATE_VARIANT[tx.state],
        state_icon=STATE_ICON[tx.state], href=href, selected=tx.id == selected_id)


@dataclass
class InvoiceView:
    document_id: int
    title: str
    number: str
    amount: str
    correspondent: str
    date: str
    link: str          # "" when no public Paperless URL is configured
    default_share: str = ""


def invoice_view(document_id: int, inv: Invoice | None, lang: str, public_url: str) -> InvoiceView:
    link = f"{public_url}/documents/{document_id}/details" if public_url else ""
    if inv is None:
        return InvoiceView(document_id, f"#{document_id}", "", "–", "", "–", link)
    return InvoiceView(document_id, inv.title or f"#{document_id}", inv.invoice_number,
                       money(inv.amount, inv.currency, lang), inv.correspondent, day(inv.created, lang), link,
                       f"{inv.amount:.2f}" if inv.amount is not None else "")


@dataclass
class ReasonView:
    label: str
    detail: str
    points: str
    negative: bool


@dataclass
class SuggestionView:
    id: int
    score: int
    invoices: list[InvoiceView]
    reasons: list[ReasonView]
    rejected: bool


def suggestion_view(s: Suggestion, invoices: dict[int, Invoice], t: dict, lang: str, public_url: str) -> SuggestionView:
    reasons = [ReasonView(t.get(f"reason.{r.code}", r.code), r.detail, f"{r.points:+d}", r.points < 0)
               for r in s.reasons]
    return SuggestionView(s.id, s.score, [invoice_view(d, invoices.get(d), lang, public_url) for d in s.document_ids],
                          reasons, str(s.state) == "rejected")


@dataclass
class StatementRow:
    id: int
    account: str
    period: str
    opening: str
    closing: str
    source: str
    count: int
    href: str


def statement_row(st: Statement, count: int, lang: str, href: str) -> StatementRow:
    iban = st.account_iban
    grouped = " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))
    return StatementRow(st.id, grouped, f"{day(st.period_start, lang)} – {day(st.period_end, lang)}",
                        money(st.opening_balance, st.currency, lang), money(st.closing_balance, st.currency, lang),
                        f"{st.source_name} ({st.source_format})", count, href)


@dataclass
class ChangeView:
    label: str
    value: str


@dataclass
class WriteRow:
    allocation_id: int
    tx: TxRow
    invoice: InvoiceView
    share: str
    by: str
    changes: list[ChangeView] = field(default_factory=list)
    note: str = ""


def describe_patch(patch: dict | None, field_names: dict[int, str], tag_names: dict[int, str],
                   current: dict) -> list[ChangeView]:
    """A PATCH body in words: which named field gets a new value, which tags go and come.

    The PATCH carries the document's complete field list; only fields named in `field_names` whose value differs
    from `current` (the document as it is) are shown."""
    if not patch:
        return []
    before = {cf.get("field"): cf.get("value") for cf in current.get("custom_fields") or []}
    out = []
    for item in patch.get("custom_fields", []):
        name = field_names.get(item["field"])
        if name and before.get(item["field"]) != item["value"]:
            value = item["value"]
            out.append(ChangeView(name, ", ".join(f"#{v}" for v in value) if isinstance(value, list) else str(value)))
    if "tags" in patch:
        new, old = set(patch["tags"]), set(current.get("tags") or [])
        out += [ChangeView("tag", f"+ {tag_names.get(i, i)}") for i in sorted(new - old)]
        out += [ChangeView("tag", f"− {tag_names.get(i, i)}") for i in sorted(old - new)]
    return out


def allocation_share(a: Allocation, currency: str, lang: str) -> str:
    return money(a.amount, currency, lang)
