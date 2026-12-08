"""Shared pytest setup: a populated Paperless stand-in and a resolved mapping for it.

test_repo.py is the repo hygiene script from repokit (stdlib only, exits on its own); scripts/check.sh runs it
directly, pytest must not import it as a test module.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_paperless import TOKEN, FakePaperless  # noqa: E402

from invoiceless.paperless.client import PaperlessClient  # noqa: E402
from invoiceless.paperless.mapping import MappingConfig, resolve  # noqa: E402

collect_ignore = ["test_repo.py", "fake_paperless.py"]

MAPPING = {
    "invoice_document_types": ["Invoice"],
    "statement_document_type": "Bank statement",
    "fields": {"amount": "Amount", "paid_on": "Paid on", "invoice_number": "Invoice number",
               "iban": "IBAN", "statement_link": "Related documents"},
    "tags": {"open": "open", "paid": "paid"},
}


def populate(fake: FakePaperless) -> dict:
    """A small synthetic installation; returns the ids by name."""
    ids = {
        "Invoice": fake.add("document_types", "Invoice"),
        "Bank statement": fake.add("document_types", "Bank statement"),
        "Letter": fake.add("document_types", "Letter"),
        "Amount": fake.add("custom_fields", "Amount", data_type="monetary"),
        "Paid on": fake.add("custom_fields", "Paid on", data_type="date"),
        "Invoice number": fake.add("custom_fields", "Invoice number", data_type="string"),
        "IBAN": fake.add("custom_fields", "IBAN", data_type="string"),
        "Related documents": fake.add("custom_fields", "Related documents", data_type="documentlink"),
        "Note": fake.add("custom_fields", "Note", data_type="string"),
        "open": fake.add("tags", "open"),
        "paid": fake.add("tags", "paid"),
        "inbox": fake.add("tags", "inbox"),
        "Example Supplier Ltd": fake.add("correspondents", "Example Supplier Ltd"),
    }
    return ids


@pytest.fixture
def fake():
    with FakePaperless() as server:
        server.ids = populate(server)
        yield server


@pytest.fixture
def client(fake):
    return PaperlessClient(fake.url, TOKEN, timeout=5)


@pytest.fixture
def mapping(client):
    return resolve(client, MappingConfig.from_dict(MAPPING))
