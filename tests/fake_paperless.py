"""A local stand-in for the Paperless-ngx REST API, enough for InvoiceLess.

Runs a real HTTP server on 127.0.0.1 in a thread, so the client's URL building, headers, pagination and
error handling are exercised for real. Behaviour copied from Paperless where InvoiceLess depends on it:

- token authentication (`Authorization: Token ...`), 401 otherwise
- list answers `{"count", "next", "previous", "results"}` with absolute `next` links, `page` and `page_size`
- `document_type__id__in` and `fields` on the document list
- PATCH of a document replaces the lists it carries (`tags`, `custom_fields`); a custom field value is
  checked against its data type (date as YYYY-MM-DD, documentlink as a list of existing document ids)

Every request is recorded in `requests` (method, path, JSON body) for assertions.
"""
from __future__ import annotations

import copy
import json
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "test-token-not-a-secret"


class FakePaperless:
    def __init__(self, *, link_host: str | None = None, delay_patch: float = 0.0) -> None:
        self.document_types: list[dict] = []
        self.custom_fields: list[dict] = []
        self.tags: list[dict] = []
        self.correspondents: list[dict] = []
        self.documents: dict[int, dict] = {}
        self.requests: list[tuple[str, str, object]] = []
        self.link_host = link_host          # build `next` links with another host (reverse proxy case)
        self.delay_patch = delay_patch
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self._server.block_on_close = False   # a deliberately slow request must not hold up the test
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.02,), daemon=True)

    # ------------------------------------------------------------------ setup helpers

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> FakePaperless:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add(self, collection: str, name: str, **extra: object) -> int:
        items = getattr(self, collection)
        new_id = max((i["id"] for i in items), default=0) + 1
        items.append({"id": new_id, "name": name, **extra})
        return new_id

    def add_document(self, title: str, **extra: object) -> int:
        new_id = max(self.documents, default=0) + 1
        self.documents[new_id] = {"id": new_id, "title": title, "correspondent": None, "document_type": None,
                                  "created": "2026-11-02", "tags": [], "custom_fields": [], **extra}
        return new_id

    # ------------------------------------------------------------------ HTTP

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:  # keep test output quiet
                pass

            def _send(self, status: int, body: object = None) -> None:
                data = json.dumps(body).encode() if body is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _authorized(self) -> bool:
                if self.headers.get("Authorization") != f"Token {TOKEN}":
                    self._send(401, {"detail": "Invalid token."})
                    return False
                return True

            def do_GET(self) -> None:  # noqa: N802
                fake.requests.append(("GET", self.path, None))
                if not self._authorized():
                    return
                url = urllib.parse.urlsplit(self.path)
                query = dict(urllib.parse.parse_qsl(url.query))
                path = url.path
                lists = {"/api/document_types/": fake.document_types, "/api/custom_fields/": fake.custom_fields,
                         "/api/tags/": fake.tags, "/api/correspondents/": fake.correspondents}
                if path in lists:
                    return self._list(path, query, lists[path])
                if path == "/api/documents/":
                    docs = list(fake.documents.values())
                    if "document_type__id__in" in query:
                        wanted = {int(i) for i in query["document_type__id__in"].split(",") if i}
                        docs = [d for d in docs if d.get("document_type") in wanted]
                    if "fields" in query:
                        keep = query["fields"].split(",")
                        docs = [{k: v for k, v in d.items() if k in keep} for d in docs]
                    return self._list(path, query, docs)
                m = re.fullmatch(r"/api/documents/(\d+)/", path)
                if m and int(m.group(1)) in fake.documents:
                    return self._send(200, fake.documents[int(m.group(1))])
                self._send(404, {"detail": "Not found."})

            def _list(self, path: str, query: dict, items: list) -> None:
                size = int(query.get("page_size", 25))
                page = int(query.get("page", 1))
                chunk = items[(page - 1) * size:page * size]
                nxt = None
                if page * size < len(items):
                    host = fake.link_host or self.headers.get("Host")
                    rest = urllib.parse.urlencode({**query, "page": page + 1})
                    nxt = f"http://{host}{path}?{rest}"
                self._send(200, {"count": len(items), "next": nxt, "previous": None, "results": copy.deepcopy(chunk)})

            def do_PATCH(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"null")
                fake.requests.append(("PATCH", self.path, body))
                if not self._authorized():
                    return
                if fake.delay_patch:
                    threading.Event().wait(fake.delay_patch)
                m = re.fullmatch(r"/api/documents/(\d+)/", urllib.parse.urlsplit(self.path).path)
                if not m or int(m.group(1)) not in fake.documents:
                    return self._send(404, {"detail": "Not found."})
                doc = fake.documents[int(m.group(1))]
                errors = fake.validate_custom_fields(body.get("custom_fields", []))
                if errors:
                    return self._send(400, {"custom_fields": errors})
                for key in ("tags", "custom_fields", "title"):
                    if key in body:
                        doc[key] = copy.deepcopy(body[key])
                self._send(200, doc)

        return Handler

    def validate_custom_fields(self, items: list) -> list[str]:
        types = {f["id"]: f["data_type"] for f in self.custom_fields}
        errors = []
        for item in items:
            field_id, value = item.get("field"), item.get("value")
            if field_id not in types:
                errors.append(f"unknown field {field_id}")
            elif value is None:
                continue
            elif types[field_id] == "date" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(value)):
                errors.append(f"field {field_id}: invalid date {value!r}")
            elif types[field_id] == "documentlink" and (
                    not isinstance(value, list) or any(v not in self.documents for v in value)):
                errors.append(f"field {field_id}: invalid document link {value!r}")
        return errors
