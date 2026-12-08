"""The web interface end to end: TestClient against the app, Paperless played by FakePaperless."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import MAPPING
from fastapi.testclient import TestClient

from invoiceless.config import Settings
from invoiceless.models import TransactionState
from invoiceless.paperless.mapping import MappingConfig
from invoiceless.web import i18n
from invoiceless.web.app import create_app

FIXTURES = Path(__file__).parent / "fixtures"
HEADERS = {"Remote-User": "alice", "Origin": "http://testserver"}


def add_invoice(fake, title, amount, number="", iban="", correspondent=None, created="2026-11-02"):
    ids = fake.ids
    fields = [{"field": ids["Amount"], "value": f"EUR{amount}"}]
    if number:
        fields.append({"field": ids["Invoice number"], "value": number})
    if iban:
        fields.append({"field": ids["IBAN"], "value": iban})
    return fake.add_document(title, document_type=ids["Invoice"], tags=[ids["open"]], custom_fields=fields,
                             correspondent=correspondent or ids["Example Supplier Ltd"], created=created)


@pytest.fixture
def invoices(fake):
    return [add_invoice(fake, f"Invoice {n}", amount, f"RE-2026-{n:03d}", "AT483200000012345864")
            for n, amount in enumerate(["149.50", "80.00", "1234.56", "42.00", "300.00", "200.00", "500.00"], 1)]


def make(tmp_path, fake=None, **over):
    options = {"demo": True, "paperless_public_url": "https://paperless.example", **over}
    settings = Settings(mapping=MappingConfig.from_dict(MAPPING), database=tmp_path / "il.sqlite3",
                        paperless_url=fake.url if fake else "", paperless_token="test-token-not-a-secret" if fake else "",
                        **options)
    app = create_app(settings)
    return app, TestClient(app, headers=HEADERS)


def flash(response) -> str:
    m = re.search(r'data-flash><section>([^<]*)</section>', response.text)
    return m.group(1).strip() if m else ""


def tx_ids(app, state=None):
    return [t.id for t in app.state.service.store.transactions(state=state)]


# ------------------------------------------------------------------ frame: auth, CSRF, CSP, language, base path

def test_requests_without_the_gateway_user_are_refused(tmp_path):
    app, web = make(tmp_path)
    anon = TestClient(app)
    assert anon.get("/transactions").status_code == 401
    assert anon.get("/healthz").json()["status"] == "ok"
    assert anon.get("/static/app.css").status_code == 200
    assert web.get("/transactions").status_code == 200


def test_user_check_can_be_switched_off_for_local_use(tmp_path):
    app, _ = make(tmp_path, require_user=False)
    page = TestClient(app).get("/transactions")
    assert page.status_code == 200 and "local" in page.text


def test_a_post_from_another_site_is_refused(tmp_path):
    app, web = make(tmp_path)
    assert web.post("/receipts/mark-unmatched", headers={"Origin": "https://evil.example"}).status_code == 403
    assert web.post("/receipts/mark-unmatched", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    bare = TestClient(app, headers={"Remote-User": "alice"})
    assert bare.post("/receipts/mark-unmatched").status_code == 403
    assert web.post("/receipts/mark-unmatched", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_pages_carry_a_strict_csp_and_no_inline_code(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/demo")
    tx = tx_ids(app)[0]
    for url in ("/transactions", f"/transactions?state=all&tx={tx}", "/statements", "/receipts", "/writes"):
        page = web.get(url)
        assert page.status_code == 200, url
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert "unsafe-inline" not in page.headers["content-security-policy"]
        assert not re.search(r"<script(?![^>]*\ssrc=)", page.text), url
        assert " style=" not in page.text and "<style" not in page.text, url
        assert not re.search(r"<[^>]*\son[a-z]+=", page.text), url


def test_language_from_browser_query_and_cookie(tmp_path):
    _, web = make(tmp_path)
    assert "Buchungen" in web.get("/transactions", headers={"Accept-Language": "de-AT,de;q=0.9"}).text
    assert ">Transactions<" in web.get("/transactions", headers={"Accept-Language": "en"}).text
    web.get("/transactions?lang=de", headers={"Accept-Language": "en"})
    assert "Buchungen" in web.get("/transactions", headers={"Accept-Language": "en"}).text


def test_translations_have_the_same_keys():
    assert set(i18n.EN) == set(i18n.DE)
    assert all(i18n.DE[k] for k in i18n.DE)


@pytest.mark.parametrize("prefix", ["/invoiceless", ""])
def test_served_under_a_sub_path_with_or_without_a_stripping_proxy(tmp_path, prefix):
    app, web = make(tmp_path, base_path="/invoiceless")
    page = web.get(f"{prefix}/statements")
    assert page.status_code == 200
    assert 'href="/invoiceless/static/c22/css/c22.css' in page.text
    assert 'action="/invoiceless/statements/upload"' in page.text
    assert web.get(f"{prefix}/static/app.js").status_code == 200
    home = web.get(f"{prefix}/", follow_redirects=False)
    assert home.headers["location"] == "/invoiceless/transactions"


# ------------------------------------------------------------------ the click-through

def test_demo_statement_suggest_confirm_in_dry_run(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    done = web.post("/statements/demo")
    assert "✅" in flash(done) and "suggestions" in flash(done)
    store = app.state.service.store
    with_suggestion = [t for t in tx_ids(app) if store.suggestions(t)]
    assert len(with_suggestion) >= 4
    tx = with_suggestion[0]
    page = web.get(f"/transactions?state=open&tx={tx}")
    assert "amount matches" in page.text and "https://paperless.example/documents/" in page.text
    best = store.suggestions(tx)[0]
    confirmed = web.post(f"/transactions/{tx}/confirm", data={"suggestion_id": best.id},
                         headers={"Referer": f"http://testserver/transactions?state=open&tx={tx}"})
    assert flash(confirmed) == "✅ Confirmed."
    assert store.get_transaction(tx).state is TransactionState.ALLOCATED
    assert store.allocations(tx)[0].confirmed_by == "alice"
    assert not [r for r in fake.requests if r[0] == "PATCH"], "dry run must not write"
    writes = web.get("/writes")
    assert "Paid on" in writes.text and "+ paid" in writes.text and "− open" in writes.text
    assert "Write to Paperless now" not in writes.text
    assert web.post("/writes/run").url.path == "/writes"
    assert not [r for r in fake.requests if r[0] == "PATCH"]


def test_confirm_writes_at_once_when_dry_run_is_off(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake, dry_run=False)
    assert "Dry run" not in web.post("/statements/demo").text
    store = app.state.service.store
    tx = next(t for t in tx_ids(app) if store.suggestions(t) and len(store.suggestions(t)[0].document_ids) == 1)
    best = store.suggestions(tx)[0]
    web.post(f"/transactions/{tx}/confirm", data={"suggestion_id": best.id})
    patches = [r for r in fake.requests if r[0] == "PATCH"]
    assert len(patches) == 1 and patches[0][1] == f"/api/documents/{best.document_ids[0]}/"
    doc = fake.documents[best.document_ids[0]]
    assert fake.ids["paid"] in doc["tags"] and fake.ids["open"] not in doc["tags"]
    assert store.pending_writes() == []


def test_reject_keeps_the_suggestion_visible_but_inactive(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/demo")
    store = app.state.service.store
    tx = next(t for t in tx_ids(app) if store.suggestions(t))
    sid = store.suggestions(tx)[0].id
    assert flash(web.post(f"/transactions/{tx}/reject", data={"suggestion_id": sid})) == "✅ Suggestion rejected."
    assert sid not in [s.id for s in store.suggestions(tx)]
    again = web.get(f"/transactions?state=open&tx={tx}")
    assert flash(again) == "", "a message is shown once"
    page = again.text
    assert "Rejected" in page
    assert f'name="suggestion_id" value="{sid}"' not in page


def test_manual_assignment_to_several_invoices(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/demo")
    store = app.state.service.store
    tx = next(t for t in tx_ids(app) if store.get_transaction(t).counterparty_name == "Sample Bookshop")
    page = web.get(f"/transactions?state=open&tx={tx}&q=invoice")
    assert "Assign by hand" in page.text and f'name="amount_{invoices[0]}"' in page.text
    wrong = web.post(f"/transactions/{tx}/manual", data={"doc": [invoices[0], invoices[1]],
                                                          f"amount_{invoices[0]}": "10", f"amount_{invoices[1]}": "10"})
    assert flash(wrong).startswith("❌") and store.get_transaction(tx).state is TransactionState.OPEN
    ok = web.post(f"/transactions/{tx}/manual", data={"doc": [invoices[0], invoices[1]],
                                                       f"amount_{invoices[0]}": "20,00", f"amount_{invoices[1]}": "3.90"})
    assert flash(ok) == "✅ Confirmed."
    assert sorted((a.document_id, str(a.amount)) for a in store.allocations(tx)) == [
        (invoices[0], "20.00"), (invoices[1], "3.90")]


def test_manual_single_invoice_takes_the_payment(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/demo")
    store = app.state.service.store
    tx = next(t for t in tx_ids(app) if store.get_transaction(t).counterparty_name == "Sample Bookshop")
    assert flash(web.post(f"/transactions/{tx}/manual", data={"doc": [invoices[3]]})) == "✅ Confirmed."
    assert [(a.document_id, str(a.amount)) for a in store.allocations(tx)] == [(invoices[3], "23.90")]
    assert flash(web.post(f"/transactions/{tx}/manual", data={})).startswith("❌")


def test_receipt_missing_list_export_and_arrival(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/demo")
    store = app.state.service.store
    fee = next(t for t in tx_ids(app) if store.get_transaction(t).remittance == "Account fee")
    web.post(f"/transactions/{fee}/state", data={"state": "no_receipt_needed"})
    assert store.get_transaction(fee).state is TransactionState.NO_RECEIPT_NEEDED
    marked = web.post("/receipts/mark-unmatched")
    count = int(re.search(r"(\d+) transactions marked", marked.text).group(1))
    missing = tx_ids(app, TransactionState.RECEIPT_MISSING)
    assert count == len(missing) >= 1 and fee not in missing
    assert all(not store.suggestions(t) for t in missing)
    csv = web.get("/receipts.csv")
    assert csv.headers["content-type"].startswith("text/csv")
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("booking_date;amount") and len(lines) == len(missing) + 1
    assert "Sample Bookshop" in csv.text and "AT611904300234573201" in csv.text
    arrived = web.post(f"/receipts/{missing[0]}/arrived")
    assert store.get_transaction(missing[0]).state is TransactionState.OPEN
    assert arrived.url.params["tx"] == str(missing[0])


def test_unknown_state_and_unknown_transaction_are_reported(tmp_path):
    app, web = make(tmp_path)
    web.post("/statements/upload", files={"file": ("s.xml", (FIXTURES / "camt053-v02.xml").read_bytes())})
    tx = tx_ids(app)[0]
    assert flash(web.post(f"/transactions/{tx}/state", data={"state": "gone"})).startswith("❌")
    assert flash(web.post("/transactions/9999/state", data={"state": "open"})).startswith("❌")
    assert web.get("/transactions?tx=9999&state=bogus").status_code == 200


# ------------------------------------------------------------------ statements

def test_upload_camt_and_list_statements(tmp_path):
    app, web = make(tmp_path)
    data = (FIXTURES / "camt053-v02.xml").read_bytes()
    done = web.post("/statements/upload", files={"file": ("../../etc/s.xml", data)})
    assert flash(done).startswith("✅ Imported: 5 new")
    assert done.url.params["statement"]
    page = web.get("/statements").text
    assert "s.xml (camt053)" in page and "../" not in page
    again = web.post("/statements/upload", files={"file": ("s.xml", data)})
    assert flash(again).startswith("❌") and "already" in flash(again)


def test_unbalanced_statement_is_refused(tmp_path):
    app, web = make(tmp_path)
    data = (FIXTURES / "camt053-v02.xml").read_bytes().replace(b"1456.20", b"1456.21")
    refused = web.post("/statements/upload", files={"file": ("s.xml", data)})
    assert flash(refused).startswith("❌") and "balance" in flash(refused)
    assert tx_ids(app) == []


def test_demo_switch_and_missing_paperless(tmp_path):
    app, web = make(tmp_path, demo=False)
    page = web.get("/statements").text
    assert "Create demo statement" not in page and "Paperless is not connected" in page
    assert flash(web.post("/statements/demo")).startswith("❌")
    app2, web2 = make(tmp_path / "b")
    done = web2.post("/statements/demo")
    assert flash(done).startswith("✅") and len(tx_ids(app2)) >= 4


def test_paperless_failure_is_shown_not_crashed(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/upload", files={"file": ("s.xml", (FIXTURES / "camt053-v02.xml").read_bytes())})
    bad = replace(app.state.service.settings, mapping=MappingConfig.from_dict({**MAPPING, "tags": {"open": "missing",
                                                                                                  "paid": "paid"}}))
    app.state.service.settings = bad
    app.state.service._mapping = None
    app.state.service._invoices_at = None
    page = web.get(f"/transactions?state=all&tx={tx_ids(app)[0]}")
    assert page.status_code == 200 and "Paperless could not be read" in page.text


def test_confirming_a_collective_suggestion_splits_by_invoice_amount(tmp_path, fake, invoices):
    app, web = make(tmp_path, fake)
    web.post("/statements/demo")
    store = app.state.service.store
    tx, group = next((t, s) for t in tx_ids(app) for s in store.suggestions(t) if len(s.document_ids) == 2)
    assert flash(web.post(f"/transactions/{tx}/confirm", data={"suggestion_id": group.id})) == "✅ Confirmed."
    inv = app.state.service.invoices()
    assert sorted((a.document_id, a.amount) for a in store.allocations(tx)) == sorted(
        (d, inv[d].amount) for d in group.document_ids)
    page = web.get(f"/transactions?state=allocated&tx={tx}").text
    assert "Allocated to" in page and "Assign by hand" not in page


def test_incoming_money_carries_a_sign_not_only_a_colour(tmp_path, fake, invoices):
    _, web = make(tmp_path, fake)
    web.post("/statements/demo")
    page = web.get("/transactions?state=all").text
    assert "+1,200.00 EUR" in page and "-23.90 EUR" in page
    assert "+1.200,00 EUR" in web.get("/transactions?state=all&lang=de").text


def test_describe_patch_shows_only_what_changes():
    from invoiceless.web.viewmodels import describe_patch
    current = {"tags": [1, 3], "custom_fields": [{"field": 5, "value": "2026-11-02"}, {"field": 6, "value": "x"}]}
    patch = {"tags": [2, 3], "custom_fields": [{"field": 5, "value": "2026-11-02"}, {"field": 6, "value": "x"},
                                               {"field": 7, "value": [12]}]}
    changes = describe_patch(patch, {5: "Paid on", 7: "Related"}, {1: "open", 2: "paid"}, current)
    assert [(c.label, c.value) for c in changes] == [("Related", "#12"), ("tag", "+ paid"), ("tag", "− open")]
    assert describe_patch(None, {}, {}, current) == []
