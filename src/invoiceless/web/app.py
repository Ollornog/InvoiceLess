"""The web interface: transactions left, suggestions right; statements, missing receipts, Paperless writes.

Server-rendered (Jinja), forms with POST and redirect, one small script for conveniences (no inline script or
style, so the Content-Security-Policy stays strict). Runs behind a forward-auth gateway: the user comes from the
gateway's header (`Remote-User` by default); a request without it is refused unless `require_user = false`.
"""
from __future__ import annotations

import csv
import io
import threading
import urllib.parse
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import __version__
from ..config import Settings
from ..models import TransactionState
from ..paperless.client import PaperlessClient, PaperlessError
from ..paperless.mapping import MappingError
from ..money import MoneyError
from ..service import Service, ServiceError
from ..store import Store, StoreError
from . import i18n
from . import viewmodels as vm

HERE = Path(__file__).resolve().parent
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
FLASH_COOKIE = "il_flash"
LANG_COOKIE = "il_lang"
MAX_UPLOAD = 20 * 1024 * 1024
FILTERS = ["open", "receipt_missing", "allocated", "no_receipt_needed", "all"]


def create_app(settings: Settings, *, client: PaperlessClient | None = None, store: Store | None = None) -> FastAPI:
    if client is None and settings.paperless_url and settings.paperless_token:
        client = PaperlessClient(settings.paperless_url, settings.paperless_token)
    if store is None:
        settings.database.parent.mkdir(parents=True, exist_ok=True)
        store = Store(settings.database, shared=True)
    service = Service(settings, store, client)
    lock = threading.Lock()   # one request at a time: SQLite connection and caches are shared

    app = FastAPI(title="InvoiceLess", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")

    # ------------------------------------------------------------------ request frame

    @app.middleware("http")
    async def frame(request: Request, call_next):
        path, root = request.scope["path"], request.scope.get("root_path", "")
        if root and path.startswith(root):
            path = path[len(root):]
        public = path.startswith("/static/") or path == "/healthz"
        if not public:
            user = request.headers.get(settings.user_header, "").strip()
            if settings.require_user and not user:
                return _plain(request, 401, "auth.missing")
            if request.method == "POST" and not _same_origin(request):
                return _plain(request, 403, "csrf.refused")
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def _plain(request: Request, status: int, key: str) -> Response:
        lang = _lang(request)
        return HTMLResponse(f"<!doctype html><meta charset=utf-8><title>InvoiceLess</title><p>{i18n.TABLES[lang][key]}</p>",
                            status_code=status, headers={"Content-Security-Policy": CSP})

    def _lang(request: Request) -> str:
        return i18n.pick(request.query_params.get("lang"), request.cookies.get(LANG_COOKIE),
                         request.headers.get("accept-language", ""))

    def _base(request: Request) -> str:
        return request.scope.get("root_path", "").rstrip("/")

    def _user(request: Request) -> str:
        return request.headers.get(settings.user_header, "").strip() or "local"

    def render(request: Request, name: str, **ctx) -> HTMLResponse:
        lang = _lang(request)
        t = i18n.TABLES[lang]
        flash = urllib.parse.unquote(request.cookies.get(FLASH_COOKIE, ""))
        kind, _, text = flash.partition("|")
        response = templates.TemplateResponse(request, name, {
            "t": t, "lang": lang, "base": _base(request), "version": __version__, "dry_run": settings.dry_run,
            "demo": settings.demo, "paperless": service.client is not None, "user": _user(request),
            "path": request.url.path[len(_base(request)):] or "/", "flash": text, "flash_kind": kind or "info",
            "other_lang": "en" if lang == "de" else "de", **ctx})
        if flash:
            response.delete_cookie(FLASH_COOKIE, path="/")
        if request.query_params.get("lang") in i18n.TABLES:
            response.set_cookie(LANG_COOKIE, lang, max_age=365 * 86400, httponly=True, samesite="lax", path="/")
        return response

    def redirect(request: Request, target: str, message: str = "", kind: str = "info") -> RedirectResponse:
        response = RedirectResponse(_base(request) + target, status_code=303)
        if message:
            response.set_cookie(FLASH_COOKIE, urllib.parse.quote(f"{kind}|{message}"), max_age=60, httponly=True,
                                samesite="lax", path="/")
        return response

    def tr(request: Request, key: str, **kw) -> str:
        return i18n.TABLES[_lang(request)][key].format(**kw)

    def invoices_or_error(request: Request) -> tuple[dict, str]:
        if service.client is None:
            return {}, ""
        try:
            return service.invoices(), ""
        except (PaperlessError, MappingError, MoneyError) as exc:
            return {}, f"{tr(request, 'paperless.error')}: {exc}"

    # ------------------------------------------------------------------ pages

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    @app.get("/")
    def home(request: Request) -> RedirectResponse:
        return redirect(request, "/transactions")

    @app.get("/transactions", response_class=HTMLResponse)
    def transactions(request: Request, state: str = "open", tx: int | None = None, statement: int | None = None,
                     q: str = ""):
        lang, t = _lang(request), i18n.TABLES[_lang(request)]
        base = _base(request)
        state = state if state in FILTERS else "open"
        with lock:
            invoices, error = invoices_or_error(request)
            rows = service.store.transactions(state=None if state == "all" else TransactionState(state),
                                              statement_id=statement)
            selected = None
            if tx is not None:
                try:
                    selected = service.store.get_transaction(tx)
                except StoreError:
                    selected = None
            detail = _detail(selected, invoices, t, lang, q) if selected else None
        query = {"state": state, **({"statement": statement} if statement else {})}
        tx_rows = [vm.tx_row(r, t, lang, f"{base}/transactions?{urllib.parse.urlencode({**query, 'tx': r.id})}",
                             tx) for r in rows]
        filters = [{"key": f, "label": t["tx.filter.all"] if f == "all" else t[f"state.{f}"],
                    "href": f"{base}/transactions?{urllib.parse.urlencode({**query, 'state': f})}",
                    "current": f == state} for f in FILTERS]
        return render(request, "transactions.html", rows=tx_rows, filters=filters, detail=detail, error=error,
                      state=state, statement=statement or "")

    def _detail(tx, invoices, t, lang, q):
        public = settings.paperless_public_url
        suggestions = [vm.suggestion_view(s, invoices, t, lang, public)
                       for s in service.store.suggestions(tx.id, include_rejected=True)]
        allocations = [(vm.invoice_view(a.document_id, invoices.get(a.document_id), lang, public),
                        vm.money(a.amount, tx.currency, lang)) for a in service.store.allocations(tx.id)]
        manual = []
        if tx.state is TransactionState.OPEN and invoices:
            paid = abs(tx.amount)
            needle = q.casefold().strip()
            pool = [i for i in invoices.values()
                    if not needle or needle in f"{i.title} {i.invoice_number} {i.correspondent}".casefold()]
            pool.sort(key=lambda i: (abs((i.amount or Decimal(0)) - paid), i.document_id))
            manual = [vm.invoice_view(i.document_id, i, lang, public) for i in pool[:25]]
        st = service.store.get_statement(tx.statement_id)
        return {"tx": vm.tx_row(tx, t, lang, "", tx.id), "iban": tx.counterparty_iban or "–",
                "reference": tx.end_to_end_id if tx.end_to_end_id not in ("", "NOTPROVIDED") else "–",
                "statement": st.source_name, "suggestions": suggestions, "allocations": allocations,
                "manual": manual, "q": q, "open": tx.state is TransactionState.OPEN,
                "paid": f"{abs(tx.amount):.2f}"}

    def back_to(request: Request, tx_id: int) -> str:
        ref = urllib.parse.urlsplit(request.headers.get("referer", ""))
        query = dict(urllib.parse.parse_qsl(ref.query))
        query.pop("q", None)
        query["tx"] = str(tx_id)
        return "/transactions?" + urllib.parse.urlencode(query)

    def guarded(request: Request, tx_id: int, action, ok_key: str):
        with lock:
            try:
                action()
            except (ServiceError, StoreError, PaperlessError, MappingError, MoneyError) as exc:
                return redirect(request, back_to(request, tx_id), str(exc), "destructive")
        return redirect(request, back_to(request, tx_id), tr(request, ok_key), "success")

    @app.post("/transactions/{tx_id}/confirm")
    def confirm(request: Request, tx_id: int, suggestion_id: int = Form(...)):
        def act():
            service.confirm_suggestion(tx_id, suggestion_id, _user(request))
            _write_now()
        return guarded(request, tx_id, act, "msg.confirmed")

    def _write_now():
        if not settings.dry_run:
            service.write_pending()

    @app.post("/transactions/{tx_id}/reject")
    def reject(request: Request, tx_id: int, suggestion_id: int = Form(...)):
        return guarded(request, tx_id, lambda: service.store.reject_suggestion(suggestion_id), "msg.rejected")

    @app.post("/transactions/{tx_id}/manual")
    async def manual(request: Request, tx_id: int):
        form = await request.form()
        docs = [int(d) for d in form.getlist("doc") if str(d).isdigit()]

        def act():
            tx = service.store.get_transaction(tx_id)
            if not docs:
                raise ServiceError("no invoice ticked")
            shares = []
            for d in docs:
                raw = str(form.get(f"amount_{d}", "")).strip().replace(",", ".")
                if raw:
                    try:
                        shares.append((d, Decimal(raw)))
                    except InvalidOperation as exc:
                        raise ServiceError(f"not an amount: {raw!r}") from exc
                elif len(docs) == 1:
                    shares.append((d, abs(tx.amount)))
                else:
                    inv = service.invoice(d)
                    if inv is None or inv.amount is None:
                        raise ServiceError(f"invoice #{d} has no amount: enter its share")
                    shares.append((d, inv.amount))
            service.confirm_manual(tx_id, shares, _user(request))
            _write_now()
        return guarded(request, tx_id, act, "msg.confirmed")

    @app.post("/transactions/{tx_id}/state")
    def set_state(request: Request, tx_id: int, state: str = Form(...)):
        def act():
            try:
                target = TransactionState(state)
            except ValueError as exc:
                raise ServiceError(f"unknown state {state!r}") from exc
            service.mark(tx_id, target)
        return guarded(request, tx_id, act, "msg.state")

    @app.post("/transactions/{tx_id}/refresh")
    def refresh_one(request: Request, tx_id: int):
        with lock:
            try:
                count = service.refresh_suggestions(transaction_id=tx_id)
            except (ServiceError, StoreError, PaperlessError, MappingError, MoneyError) as exc:
                return redirect(request, back_to(request, tx_id), str(exc), "destructive")
        return redirect(request, back_to(request, tx_id), tr(request, "msg.refreshed", count=count))

    @app.get("/statements", response_class=HTMLResponse)
    def statements(request: Request):
        lang, base = _lang(request), _base(request)
        with lock:
            rows = []
            for st_id in service.store.statement_ids():
                st = service.store.get_statement(st_id)
                count = len(service.store.transactions(statement_id=st_id))
                rows.append(vm.statement_row(st, count, lang, f"{base}/transactions?state=all&statement={st_id}"))
        return render(request, "statements.html", rows=rows)

    def _imported(request: Request, outcome) -> RedirectResponse:
        inserted = sum(r.inserted for r in outcome.results)
        duplicates = sum(r.duplicates for r in outcome.results)
        target = f"/transactions?state=all&statement={outcome.results[-1].statement_id}" if outcome.results else "/statements"
        return redirect(request, target, tr(request, "st.imported", inserted=inserted, duplicates=duplicates,
                                            suggested=outcome.suggested), "success")

    @app.post("/statements/upload")
    async def upload(request: Request, file: UploadFile):
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            return redirect(request, "/statements", "file too large", "destructive")
        with lock:
            try:
                outcome = service.import_camt(data, Path(file.filename or "statement.xml").name)
            except (ServiceError, PaperlessError, MappingError, MoneyError) as exc:
                return redirect(request, "/statements", str(exc), "destructive")
        return _imported(request, outcome)

    @app.post("/statements/demo")
    def demo(request: Request):
        with lock:
            try:
                outcome = service.import_demo()
            except (ServiceError, PaperlessError, MappingError, MoneyError) as exc:
                return redirect(request, "/statements", str(exc), "destructive")
        return _imported(request, outcome)

    @app.post("/suggestions/refresh")
    def refresh_all(request: Request):
        with lock:
            try:
                count = service.refresh_suggestions()
            except (ServiceError, PaperlessError, MappingError, MoneyError) as exc:
                return redirect(request, "/statements", str(exc), "destructive")
        return redirect(request, "/transactions", tr(request, "msg.refreshed", count=count))

    @app.get("/receipts", response_class=HTMLResponse)
    def receipts(request: Request):
        lang, t, base = _lang(request), i18n.TABLES[_lang(request)], _base(request)
        with lock:
            rows = [vm.tx_row(r, t, lang, f"{base}/transactions?state=receipt_missing&tx={r.id}", None)
                    for r in service.store.transactions(state=TransactionState.RECEIPT_MISSING)]
        return render(request, "receipts.html", rows=rows)

    @app.get("/receipts.csv")
    def receipts_csv(request: Request) -> Response:
        with lock:
            rows = service.store.transactions(state=TransactionState.RECEIPT_MISSING)
            accounts = {r.statement_id: service.store.get_statement(r.statement_id).account_iban for r in rows}
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";")
        writer.writerow(["booking_date", "amount", "currency", "counterparty", "counterparty_iban", "remittance",
                         "account"])
        for r in rows:
            writer.writerow([r.booking_date.isoformat(), f"{r.amount:.2f}", r.currency, r.counterparty_name,
                             r.counterparty_iban, r.remittance, accounts[r.statement_id]])
        return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="receipt-missing.csv"'})

    @app.post("/receipts/mark-unmatched")
    def mark_unmatched(request: Request):
        with lock:
            count = service.mark_unmatched_missing()
        return redirect(request, "/receipts", tr(request, "rc.marked", count=count))

    @app.post("/receipts/{tx_id}/arrived")
    def arrived(request: Request, tx_id: int):
        with lock:
            try:
                service.mark(tx_id, TransactionState.OPEN)
                if service.client is not None:
                    service.refresh_suggestions(transaction_id=tx_id)
            except (ServiceError, StoreError, PaperlessError, MappingError, MoneyError) as exc:
                return redirect(request, "/receipts", str(exc), "destructive")
        return redirect(request, f"/transactions?state=open&tx={tx_id}", tr(request, "msg.state"))

    @app.get("/writes", response_class=HTMLResponse)
    def writes(request: Request):
        lang, t = _lang(request), i18n.TABLES[_lang(request)]
        rows, error = [], ""
        with lock:
            invoices, error = invoices_or_error(request)
            names = None
            for a in service.store.pending_writes():
                tx = service.store.get_transaction(a.transaction_id)
                row = vm.WriteRow(a.id, vm.tx_row(tx, t, lang, "", None),
                                  vm.invoice_view(a.document_id, invoices.get(a.document_id), lang,
                                                  settings.paperless_public_url),
                                  vm.money(a.amount, tx.currency, lang), a.confirmed_by)
                if service.client is not None and not error:
                    try:
                        names = names or service.names()
                        doc, patch = service.preview(a)
                        row.changes = vm.describe_patch(patch, names[0], names[1], doc)
                        row.note = "" if patch else t["wr.no_change"]
                    except (ServiceError, PaperlessError, MappingError) as exc:
                        row.note = f"{t['wr.preview_failed']}: {exc}"
                rows.append(row)
        return render(request, "writes.html", rows=rows, error=error)

    @app.post("/writes/run")
    def run_writes(request: Request):
        with lock:
            try:
                outcome = service.write_pending()
            except (ServiceError, PaperlessError, MappingError) as exc:
                return redirect(request, "/writes", str(exc), "destructive")
        failed = "; ".join(f"#{k}: {v}" for k, v in outcome.failed.items())
        message = tr(request, "wr.result", written=len(outcome.written), unchanged=len(outcome.unchanged),
                     failed=len(outcome.failed)) + (f" {failed}" if failed else "")
        return redirect(request, "/writes", message, "destructive" if outcome.failed else "success")

    if settings.base_path:
        app.add_middleware(BasePath, base=settings.base_path)   # added last = runs first
    return app


class BasePath:
    """Serve the interface under a sub-path, whether or not the reverse proxy strips the prefix.

    `/invoiceless/transactions` and `/transactions` both reach the route; links are built from `root_path`, so
    they always carry the prefix the browser needs."""

    def __init__(self, app, base: str) -> None:
        self.app, self.base = app, base

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            path = scope["path"]
            if path == self.base or path.startswith(self.base + "/"):
                path = path[len(self.base):] or "/"
            scope = dict(scope, root_path=self.base, path=self.base + path)
        await self.app(scope, receive, send)


def _same_origin(request: Request) -> bool:
    """A POST must come from a page of this site (CSRF guard; the gateway cookie alone proves nothing)."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site in ("same-origin", "none")
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return False
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    return urllib.parse.urlsplit(origin).netloc == host
