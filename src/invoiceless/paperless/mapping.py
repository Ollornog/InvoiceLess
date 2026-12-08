"""Which Paperless objects InvoiceLess uses, per installation (ADR-4).

The purposes are fixed in code (amount, paid-on date, ...); their names or ids come from the configuration
and are resolved against the API once. A required purpose that cannot be resolved, or a field of the wrong
type, stops the start with a message that names every problem at once.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .client import PaperlessClient

Ref = str | int   # a name as shown in Paperless, or the numeric id


@dataclass(frozen=True)
class FieldSpec:
    purpose: str
    data_types: tuple[str, ...]
    required: bool
    meaning: str


# Paperless custom field data types: string, url, date, boolean, integer, float, monetary, select,
# documentlink (API docs). An amount may live in a float field in older installations.
FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("amount", ("monetary", "float"), True, "invoice amount"),
    FieldSpec("paid_on", ("date",), True, "date the invoice was paid"),
    FieldSpec("invoice_number", ("string",), False, "invoice number"),
    FieldSpec("iban", ("string",), False, "IBAN of the payee"),
    FieldSpec("statement_link", ("documentlink",), False, "link from the invoice to the statement document"),
)
TAGS: tuple[str, ...] = ("open", "paid")   # both optional: removed / added on confirmation


class MappingError(Exception):
    """The configuration does not fit the Paperless installation; `problems` lists every finding."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Paperless mapping: " + "; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class MappingConfig:
    """The configured references, before they are checked against Paperless."""

    invoice_document_types: tuple[Ref, ...]
    fields: dict[str, Ref] = field(default_factory=dict)
    tags: dict[str, Ref] = field(default_factory=dict)
    statement_document_type: Ref | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MappingConfig:
        """From the `[paperless]` table of the configuration file."""
        problems = []
        known = {"invoice_document_types", "statement_document_type", "fields", "tags"}
        for key in sorted(set(data) - known):
            if "token" in key.lower():
                problems.append(f"{key!r} does not belong in the file: the token comes from PAPERLESS_TOKEN")
            else:
                problems.append(f"unknown key {key!r} in [paperless]")
        types = data.get("invoice_document_types", [])
        if isinstance(types, (str, int)):
            types = [types]
        if not types:
            problems.append("invoice_document_types is empty: name at least one document type of invoices")
        fields_ = dict(data.get("fields", {}))
        tags = dict(data.get("tags", {}))
        purposes = {f.purpose for f in FIELDS}
        for key in sorted(set(fields_) - purposes):
            problems.append(f"unknown field purpose {key!r} (known: {', '.join(sorted(purposes))})")
        for key in sorted(set(tags) - set(TAGS)):
            problems.append(f"unknown tag purpose {key!r} (known: {', '.join(TAGS)})")
        for spec in FIELDS:
            if spec.required and not fields_.get(spec.purpose):
                problems.append(f"fields.{spec.purpose} is required ({spec.meaning})")
        refs = [*types, *fields_.values(), *tags.values()]
        if data.get("statement_document_type") is not None:
            refs.append(data["statement_document_type"])
        for ref in refs:
            if isinstance(ref, bool) or not isinstance(ref, (str, int)) or ref == "":
                problems.append(f"{ref!r} is neither a name nor an id")
        if problems:
            raise MappingError(problems)
        return cls(tuple(types), fields_, tags, data.get("statement_document_type"))


@dataclass(frozen=True)
class ResolvedMapping:
    """Ids of one installation; what the rest of InvoiceLess works with."""

    invoice_document_type_ids: tuple[int, ...]
    field_ids: dict[str, int]          # purpose -> custom field id (only configured purposes)
    field_types: dict[str, str]        # purpose -> Paperless data type
    tag_ids: dict[str, int]            # purpose -> tag id (only configured purposes)
    statement_document_type_id: int | None = None

    def field(self, purpose: str) -> int | None:
        return self.field_ids.get(purpose)


def _find(objects: list[dict], ref: Ref, kind: str, problems: list[str]) -> dict | None:
    """Find a Paperless object by id or name: exact name first, then a unique case-insensitive match."""
    if isinstance(ref, int):
        hit = next((o for o in objects if o.get("id") == ref), None)
        if hit is None:
            problems.append(f"{kind} with id {ref} does not exist")
        return hit
    exact = [o for o in objects if o.get("name") == ref]
    if len(exact) == 1:
        return exact[0]
    folded = [o for o in objects if str(o.get("name", "")).casefold() == ref.casefold()]
    if len(folded) == 1:
        return folded[0]
    if not folded:
        problems.append(f"{kind} {ref!r} does not exist")
    else:
        problems.append(f"{kind} {ref!r} is ambiguous ({len(folded)} objects); use its id")
    return None


def resolve(client: PaperlessClient, mapping: MappingConfig) -> ResolvedMapping:
    """Check the mapping against the installation and return the ids. Raises `MappingError` with every problem."""
    problems: list[str] = []
    doc_types = list(client.iter_results("document_types/"))
    custom_fields = list(client.iter_results("custom_fields/"))
    tags = list(client.iter_results("tags/")) if mapping.tags else []

    type_ids = []
    for ref in mapping.invoice_document_types:
        hit = _find(doc_types, ref, "document type", problems)
        if hit:
            type_ids.append(hit["id"])
    statement_type_id = None
    if mapping.statement_document_type is not None:
        hit = _find(doc_types, mapping.statement_document_type, "document type", problems)
        statement_type_id = hit["id"] if hit else None

    field_ids, field_types = {}, {}
    for spec in FIELDS:
        ref = mapping.fields.get(spec.purpose)
        if not ref:
            continue
        hit = _find(custom_fields, ref, f"custom field for {spec.purpose}", problems)
        if hit is None:
            continue
        data_type = hit.get("data_type")
        if data_type not in spec.data_types:
            problems.append(f"custom field {hit.get('name')!r} ({spec.purpose}) has type {data_type!r}, "
                            f"expected {' or '.join(spec.data_types)}")
            continue
        field_ids[spec.purpose], field_types[spec.purpose] = hit["id"], data_type

    tag_ids = {}
    for purpose in TAGS:
        ref = mapping.tags.get(purpose)
        if ref:
            hit = _find(tags, ref, f"tag for {purpose}", problems)
            if hit:
                tag_ids[purpose] = hit["id"]
    if tag_ids.get("open") is not None and tag_ids.get("open") == tag_ids.get("paid"):
        problems.append("tags.open and tags.paid are the same tag")

    if problems:
        raise MappingError(problems)
    return ResolvedMapping(tuple(type_ids), field_ids, field_types, tag_ids, statement_type_id)
