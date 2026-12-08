"""Paperless client, mapping and invoice read/write against the local stand-in."""
from datetime import date
from decimal import Decimal

import pytest
from fake_paperless import TOKEN, FakePaperless

from conftest import MAPPING, populate
from invoiceless.money import MoneyError
from invoiceless.paperless import client as client_mod
from invoiceless.paperless.client import PaperlessClient, PaperlessError, PaperlessTimeout
from invoiceless.paperless.invoices import open_invoices, payment_patch, write_payment
from invoiceless.paperless.mapping import MappingConfig, MappingError, resolve


# ---------------------------------------------------------------- client

def test_client_refuses_missing_url_or_token():
    with pytest.raises(PaperlessError, match="PAPERLESS_URL"):
        PaperlessClient("", TOKEN)
    with pytest.raises(PaperlessError, match="PAPERLESS_TOKEN"):
        PaperlessClient("http://localhost:8000", "")
    with pytest.raises(PaperlessError, match="http"):
        PaperlessClient("ftp://localhost", TOKEN)


def test_client_from_env_and_repr_hides_token():
    c = PaperlessClient.from_env({"PAPERLESS_URL": "https://paperless.example.org/sub/", "PAPERLESS_TOKEN": TOKEN})
    assert TOKEN not in repr(c) and "paperless.example.org/sub/api" in repr(c)


def test_wrong_token_is_an_error_with_status(fake):
    with pytest.raises(PaperlessError) as err:
        PaperlessClient(fake.url, "wrong").get("tags/")
    assert err.value.status == 401


def test_pagination_follows_next_and_sends_the_token(fake, client, monkeypatch):
    monkeypatch.setattr(client_mod, "PAGE_SIZE", 2)
    for n in range(5):
        fake.add_document(f"doc {n}")
    titles = [d["title"] for d in client.iter_results("documents/")]
    assert titles == [f"doc {n}" for n in range(5)]
    assert sum(1 for m, p, _ in fake.requests if p.startswith("/api/documents/")) == 3


def test_next_link_with_foreign_host_stays_on_the_configured_server(monkeypatch):
    # Behind a reverse proxy Paperless may build links with another host; the token must not go there.
    with FakePaperless(link_host="attacker.example.com") as fake:
        monkeypatch.setattr(client_mod, "PAGE_SIZE", 1)
        fake.add("tags", "a"), fake.add("tags", "b")
        names = [t["name"] for t in PaperlessClient(fake.url, TOKEN).iter_results("tags/")]
        assert names == ["a", "b"]


def test_next_link_outside_the_api_is_refused(fake, client):
    with pytest.raises(PaperlessError, match="outside the API"):
        client.get("http://elsewhere.example.com/admin/?page=2")


def test_sub_path_installation(fake):
    c = PaperlessClient(fake.url + "/paperless/", TOKEN)
    with pytest.raises(PaperlessError) as err:   # the stand-in serves /api only: proves the prefix is used
        c.get("tags/")
    assert err.value.status == 404
    assert fake.requests[-1][1].startswith("/paperless/api/tags/")


def test_timeout_is_its_own_error():
    with FakePaperless(delay_patch=1.0) as fake:
        fake.add_document("slow")
        c = PaperlessClient(fake.url, TOKEN, timeout=0.2)
        with pytest.raises(PaperlessTimeout):
            c.patch("documents/1/", {"title": "x"})


def test_unreachable_server_is_an_error():
    with pytest.raises(PaperlessError):
        PaperlessClient("http://127.0.0.1:9", TOKEN, timeout=2).get("tags/")


# ---------------------------------------------------------------- mapping

def test_mapping_resolves_names_and_ids(fake, client):
    data = {**MAPPING, "fields": {**MAPPING["fields"], "amount": fake.ids["Amount"]},
            "invoice_document_types": ["invoice"]}           # case-insensitive unique match
    m = resolve(client, MappingConfig.from_dict(data))
    assert m.invoice_document_type_ids == (fake.ids["Invoice"],)
    assert m.statement_document_type_id == fake.ids["Bank statement"]
    assert m.field_ids == {"amount": fake.ids["Amount"], "paid_on": fake.ids["Paid on"],
                           "invoice_number": fake.ids["Invoice number"], "iban": fake.ids["IBAN"],
                           "statement_link": fake.ids["Related documents"]}
    assert m.tag_ids == {"open": fake.ids["open"], "paid": fake.ids["paid"]}


def test_mapping_lists_every_problem_at_once(fake, client):
    data = {"invoice_document_types": ["Invoice", "Receipt"],
            "fields": {"amount": "Note", "paid_on": "Paid on", "iban": 999},
            "tags": {"open": "open", "paid": "open"}}
    with pytest.raises(MappingError) as err:
        resolve(client, MappingConfig.from_dict(data))
    text = " | ".join(err.value.problems)
    assert "document type 'Receipt' does not exist" in text
    assert "'Note' (amount) has type 'string'" in text
    assert "id 999 does not exist" in text
    assert "same tag" in text
    assert len(err.value.problems) == 4


def test_ambiguous_name_asks_for_the_id(fake, client):
    fake.add("tags", "OPEN")
    with pytest.raises(MappingError, match="ambiguous"):
        resolve(client, MappingConfig.from_dict({**MAPPING, "tags": {"open": "Open"}}))


@pytest.mark.parametrize("data, needle", [
    ({"fields": {"amount": "A", "paid_on": "P"}}, "invoice_document_types is empty"),
    ({"invoice_document_types": "Invoice", "fields": {"amount": "A"}}, "fields.paid_on is required"),
    ({**MAPPING, "token": "x"}, "PAPERLESS_TOKEN"),
    ({**MAPPING, "colour": "red"}, "unknown key 'colour'"),
    ({**MAPPING, "fields": {**MAPPING["fields"], "vat": "VAT"}}, "unknown field purpose 'vat'"),
    ({**MAPPING, "tags": {"done": "x"}}, "unknown tag purpose 'done'"),
    ({**MAPPING, "fields": {**MAPPING["fields"], "iban": True}}, "neither a name nor an id"),
])
def test_mapping_config_is_checked_before_any_request(data, needle):
    with pytest.raises(MappingError) as err:
        MappingConfig.from_dict(data)
    assert any(needle in p for p in err.value.problems), err.value.problems


def test_tags_are_optional(fake, client):
    m = resolve(client, MappingConfig.from_dict({**MAPPING, "tags": {}}))
    assert m.tag_ids == {}
    assert not any(p.startswith("/api/tags/") for _, p, _ in fake.requests)


# ---------------------------------------------------------------- invoices

def invoice_doc(fake, title, amount="EUR149.50", number="RE-2026-0042", **extra):
    ids = fake.ids
    fields = [{"field": ids["Amount"], "value": amount}, {"field": ids["Invoice number"], "value": number},
              {"field": ids["IBAN"], "value": "de89 3704 0044 0532 0130 00"}]
    return fake.add_document(title, document_type=ids["Invoice"], correspondent=ids["Example Supplier Ltd"],
                             tags=extra.pop("tags", [ids["open"], ids["inbox"]]),
                             custom_fields=fields + extra.pop("more", []), **extra)


def test_open_invoices_skip_paid_and_other_types(fake, client, mapping):
    ids = fake.ids
    a = invoice_doc(fake, "open one")
    invoice_doc(fake, "paid by field", more=[{"field": ids["Paid on"], "value": "2026-10-01"}])
    c = invoice_doc(fake, "paid field empty", more=[{"field": ids["Paid on"], "value": None}])
    invoice_doc(fake, "paid by tag", tags=[ids["paid"]])
    fake.add_document("a letter", document_type=ids["Letter"])
    got = list(open_invoices(client, mapping, default_currency="EUR"))
    assert [i.document_id for i in got] == [a, c]
    inv = got[0]
    assert (inv.amount, inv.currency, inv.invoice_number) == (Decimal("149.50"), "EUR", "RE-2026-0042")
    assert inv.iban == "DE89370400440532013000"
    assert inv.correspondent == "Example Supplier Ltd" and inv.created == date(2026, 11, 2)
    assert inv.tags == frozenset({ids["open"], ids["inbox"]})


def test_invoice_without_amount_is_still_listed(fake, client, mapping):
    invoice_doc(fake, "no amount", amount=None)
    assert [i.amount for i in open_invoices(client, mapping)] == [None]


def test_unreadable_amount_names_the_document(fake, client, mapping):
    d = invoice_doc(fake, "garbled", amount="EUR 1.234,00")
    with pytest.raises(MoneyError, match=f"document {d}"):
        list(open_invoices(client, mapping))


def test_write_payment_sets_date_tags_and_link_and_keeps_the_rest(fake, client, mapping):
    ids = fake.ids
    statement = fake.add_document("statement 2026-11", document_type=ids["Bank statement"])
    other = fake.add_document("delivery note")
    note = {"field": ids["Note"], "value": "keep me"}
    d = invoice_doc(fake, "invoice", more=[note, {"field": ids["Related documents"], "value": [other]}])
    assert write_payment(client, mapping, d, date(2026, 11, 3), statement) is True
    doc = fake.documents[d]
    values = {cf["field"]: cf["value"] for cf in doc["custom_fields"]}
    assert values[ids["Paid on"]] == "2026-11-03"
    assert values[ids["Related documents"]] == [other, statement]
    assert values[ids["Note"]] == "keep me" and values[ids["Amount"]] == "EUR149.50"
    assert doc["tags"] == [ids["inbox"], ids["paid"]]
    # A repeat finds everything in place and writes nothing.
    patches = sum(1 for m, _, _ in fake.requests if m == "PATCH")
    assert write_payment(client, mapping, d, date(2026, 11, 3), statement) is False
    assert sum(1 for m, _, _ in fake.requests if m == "PATCH") == patches


def test_payment_patch_without_optional_parts(mapping):
    from dataclasses import replace
    bare = replace(mapping, tag_ids={}, field_ids={k: v for k, v in mapping.field_ids.items()
                                                   if k != "statement_link"})
    doc = {"id": 1, "tags": [5], "custom_fields": []}
    patch = payment_patch(doc, bare, date(2026, 11, 3), statement_document_id=9)
    assert patch == {"custom_fields": [{"field": mapping.field_ids["paid_on"], "value": "2026-11-03"}]}


def test_payment_patch_changes_a_different_date(mapping):
    pid = mapping.field_ids["paid_on"]
    doc = {"id": 1, "tags": [], "custom_fields": [{"field": pid, "value": "2026-01-01"}]}
    patch = payment_patch(doc, mapping, date(2026, 11, 3), None)
    assert patch["custom_fields"] == [{"field": pid, "value": "2026-11-03"}]
    assert patch["tags"] == [mapping.tag_ids["paid"]]


def test_payment_patch_refuses_a_broken_link_value(mapping):
    doc = {"id": 1, "tags": [], "custom_fields": [{"field": mapping.field_ids["statement_link"], "value": "7"}]}
    with pytest.raises(PaperlessError, match="not a list"):
        payment_patch(doc, mapping, date(2026, 11, 3), 9)


def test_paperless_rejection_is_reported(fake, client, mapping):
    d = invoice_doc(fake, "invoice")
    with pytest.raises(PaperlessError) as err:
        write_payment(client, mapping, d, date(2026, 11, 3), statement_document_id=999)   # no such document
    assert err.value.status == 400
    assert fake.documents[d]["tags"] == [fake.ids["open"], fake.ids["inbox"]]


def test_populate_is_deterministic():
    with FakePaperless() as a, FakePaperless() as b:
        assert populate(a) == populate(b)
