"""Read open invoices from Paperless and write a confirmed payment back.

Writing touches exactly three things on an invoice: the paid-on date, the status tags (open out, paid in)
and the statement link. Every other field and tag stays as it is, because the PATCH carries the document's
complete current lists with only these changes applied.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from ..models import Invoice, normalize_iban
from ..money import MoneyError, parse_paperless_monetary
from .client import PaperlessClient, PaperlessError
from .mapping import ResolvedMapping

DOCUMENT_FIELDS = "id,title,correspondent,document_type,created,custom_fields,tags"


def _field_values(doc: dict) -> dict[int, object]:
    return {cf.get("field"): cf.get("value") for cf in doc.get("custom_fields") or []}


def _created(doc: dict) -> date | None:
    raw = str(doc.get("created") or "")[:10]
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def correspondent_names(client: PaperlessClient) -> dict[int, str]:
    return {c["id"]: str(c.get("name", "")) for c in client.iter_results("correspondents/")}


def to_invoice(doc: dict, mapping: ResolvedMapping, correspondents: dict[int, str],
               default_currency: str = "") -> Invoice:
    """A Paperless document as an `Invoice`. An unreadable amount raises `MoneyError` with the document id."""
    values = _field_values(doc)
    amount, currency = None, default_currency
    amount_id = mapping.field("amount")
    try:
        parsed = parse_paperless_monetary(values.get(amount_id), default_currency)
    except MoneyError as exc:
        raise MoneyError(f"document {doc.get('id')}: {exc}") from exc
    if parsed is not None:
        currency, amount = parsed
    text = lambda purpose: str(values.get(mapping.field(purpose)) or "").strip()  # noqa: E731
    return Invoice(
        document_id=doc["id"], title=str(doc.get("title") or ""), amount=amount, currency=currency,
        invoice_number=text("invoice_number"), iban=normalize_iban(text("iban")),
        correspondent=correspondents.get(doc.get("correspondent"), ""), created=_created(doc),
        tags=frozenset(doc.get("tags") or []))


def is_paid(doc: dict, mapping: ResolvedMapping) -> bool:
    """Paid means: the paid-on field has a value, or the document carries the paid tag."""
    if _field_values(doc).get(mapping.field("paid_on")):
        return True
    paid_tag = mapping.tag_ids.get("paid")
    return paid_tag is not None and paid_tag in (doc.get("tags") or [])


def open_invoices(client: PaperlessClient, mapping: ResolvedMapping, *,
                  default_currency: str = "") -> Iterator[Invoice]:
    """Every document of the invoice types that is not paid yet.

    Filtered by type on the server, by paid state here: "paid" is either a field value or a tag, and both
    an absent field and an empty one mean "not paid"."""
    correspondents = correspondent_names(client)
    params = {"document_type__id__in": ",".join(str(i) for i in mapping.invoice_document_type_ids),
              "fields": DOCUMENT_FIELDS, "ordering": "created"}
    for doc in client.iter_results("documents/", params):
        if not is_paid(doc, mapping):
            yield to_invoice(doc, mapping, correspondents, default_currency)


def payment_patch(doc: dict, mapping: ResolvedMapping, paid_on: date,
                  statement_document_id: int | None) -> dict | None:
    """The PATCH body that records the payment on `doc`, or None if nothing would change.

    Pure function on the current document, so it can be tested without a server and a repeat after a
    successful write produces no second write."""
    fields = [dict(cf) for cf in doc.get("custom_fields") or []]
    by_id = {cf.get("field"): cf for cf in fields}
    changed = False

    def set_field(field_id: int, value: object) -> None:
        nonlocal changed
        current = by_id.get(field_id)
        if current is None:
            fields.append({"field": field_id, "value": value})
            changed = True
        elif current.get("value") != value:
            current["value"] = value
            changed = True

    set_field(mapping.field_ids["paid_on"], paid_on.isoformat())

    link_id = mapping.field("statement_link")
    if link_id is not None and statement_document_id is not None:
        current = by_id.get(link_id, {}).get("value") or []
        if not isinstance(current, list):
            raise PaperlessError(f"document {doc.get('id')}: statement link field holds {current!r}, not a list")
        if statement_document_id not in current:
            set_field(link_id, [*current, statement_document_id])

    tags = list(doc.get("tags") or [])
    open_tag, paid_tag = mapping.tag_ids.get("open"), mapping.tag_ids.get("paid")
    new_tags = [t for t in tags if t != open_tag]
    if paid_tag is not None and paid_tag not in new_tags:
        new_tags.append(paid_tag)

    patch: dict = {}
    if changed:
        patch["custom_fields"] = fields
    if new_tags != tags:
        patch["tags"] = new_tags
    return patch or None


def write_payment(client: PaperlessClient, mapping: ResolvedMapping, document_id: int, paid_on: date,
                  statement_document_id: int | None = None) -> bool:
    """Record a confirmed payment on one invoice. True if Paperless was changed, False if it already was so.

    One read, at most one PATCH. A timeout is raised to the caller (`PaperlessTimeout`), never retried here:
    the request may still be running on the server."""
    doc = client.get(f"documents/{document_id}/")
    patch = payment_patch(doc, mapping, paid_on, statement_document_id)
    if patch is None:
        return False
    client.patch(f"documents/{document_id}/", patch)
    return True
