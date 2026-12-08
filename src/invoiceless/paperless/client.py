"""A small client for the Paperless-ngx REST API (standard library only).

Authentication is the API token (`Authorization: Token ...`). No API version is requested: the server's
default answers, as for the document classifier that runs next to Paperless in production.
"""
from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator, Mapping
from typing import Any

DEFAULT_TIMEOUT = 30.0
PAGE_SIZE = 100


class PaperlessError(Exception):
    """Paperless answered with an error, or not at all."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class PaperlessTimeout(PaperlessError):
    """No answer in time. The request may still run on the server: never resend it blindly."""


class PaperlessClient:
    def __init__(self, base_url: str, token: str, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        if not base_url:
            raise PaperlessError("no Paperless URL configured (PAPERLESS_URL)")
        if not token:
            raise PaperlessError("no Paperless API token configured (PAPERLESS_TOKEN)")
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise PaperlessError(f"Paperless URL must be http(s)://host[:port][/path], got {base_url!r}")
        self._origin = f"{parsed.scheme}://{parsed.netloc}"
        self._api = self._origin + parsed.path.rstrip("/") + "/api"
        self._token = token
        self.timeout = timeout

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **kwargs: Any) -> PaperlessClient:
        env = os.environ if env is None else env
        return cls(env.get("PAPERLESS_URL", ""), env.get("PAPERLESS_TOKEN", ""), **kwargs)

    def __repr__(self) -> str:  # never show the token
        return f"PaperlessClient({self._api!r})"

    def _url(self, path: str, params: Mapping[str, Any] | None = None) -> str:
        if path.startswith(("http://", "https://")):
            # A `next` link from a list answer. Only its path and query are used, always against the configured
            # server: behind a reverse proxy Paperless may build links with another scheme or host, and the
            # token must never travel to whatever host a link names.
            link = urllib.parse.urlsplit(path)
            api_path = urllib.parse.urlsplit(self._api).path
            if not link.path.startswith(api_path + "/"):
                raise PaperlessError(f"refusing to follow a link outside the API: {path}")
            url = self._origin + link.path + (f"?{link.query}" if link.query else "")
        else:
            url = self._api + "/" + path.lstrip("/")
        if params:
            sep = "&" if "?" in url else "?"
            url += sep + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        return url

    def request(self, method: str, path: str, *, params: Mapping[str, Any] | None = None,
                payload: Any = None) -> Any:
        """One API call; the JSON answer, or None for an empty one."""
        url = self._url(path, params)
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Token {self._token}",
            "Accept": "application/json",
            **({"Content-Type": "application/json"} if data is not None else {}),
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:500].decode("utf-8", "replace")
            raise PaperlessError(f"{method} {path}: HTTP {exc.code} {detail}", exc.code) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise PaperlessTimeout(f"{method} {path}: no answer within {self.timeout:g} s") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise PaperlessTimeout(f"{method} {path}: no answer within {self.timeout:g} s") from exc
            raise PaperlessError(f"{method} {path}: {exc.reason}") from exc
        if not body:
            return None
        try:
            return json.loads(body)
        except ValueError as exc:
            raise PaperlessError(f"{method} {path}: answer is not JSON") from exc

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        return self.request("GET", path, params=params)

    def patch(self, path: str, payload: Any) -> Any:
        return self.request("PATCH", path, payload=payload)

    def iter_results(self, path: str, params: Mapping[str, Any] | None = None) -> Iterator[dict]:
        """Every item of a paginated list, following `next` links."""
        page = self.get(path, {"page_size": PAGE_SIZE, **(params or {})})
        while True:
            if not isinstance(page, dict) or not isinstance(page.get("results"), list):
                raise PaperlessError(f"GET {path}: not a list answer")
            yield from page["results"]
            nxt = page.get("next")
            if not nxt:
                return
            page = self.get(nxt)
