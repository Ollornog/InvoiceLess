"""Settings: a TOML file for the mapping and behaviour, the environment for the connection and secrets.

    INVOICELESS_CONFIG   path of the TOML file (default: invoiceless.toml in the working directory)
    PAPERLESS_URL        base URL of Paperless-ngx (the environment wins over the file)
    PAPERLESS_TOKEN      API token; only from the environment, never from the file
    PAPERLESS_PUBLIC_URL Paperless as the browser reaches it, for links to documents (optional)
    INVOICELESS_BASE_PATH, INVOICELESS_DATABASE, INVOICELESS_DRY_RUN, INVOICELESS_DEMO,
    INVOICELESS_REQUIRE_USER, INVOICELESS_USER_HEADER
                         override the file (container use); booleans as true/false, 1/0, yes/no

Example file: examples/invoiceless.toml.
"""
from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .paperless.mapping import MappingConfig, MappingError


class ConfigError(Exception):
    """The configuration file is missing or wrong; `problems` lists every finding."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("configuration: " + "; ".join(problems))
        self.problems = problems


_TOP_KEYS = {"database", "default_currency", "base_path", "dry_run", "demo", "paperless_url", "paperless_public_url",
             "require_user", "user_header", "paperless"}


@dataclass(frozen=True)
class Settings:
    mapping: MappingConfig
    database: Path = Path("invoiceless.sqlite3")
    default_currency: str = "EUR"
    base_path: str = ""          # e.g. "/invoiceless" behind a reverse proxy; "" = served at the root
    dry_run: bool = True         # show what would be written to Paperless, write nothing
    demo: bool = False           # offer a built-in synthetic statement
    require_user: bool = True    # refuse requests without the gateway's user header
    user_header: str = "Remote-User"   # set by the forward-auth gateway, stripped from client requests there
    paperless_url: str = ""
    paperless_public_url: str = ""
    paperless_token: str = field(default="", repr=False)


def _base_path(value: str) -> str:
    value = "/" + value.strip().strip("/")
    return "" if value == "/" else value


_TRUE, _FALSE = {"1", "true", "yes", "on"}, {"0", "false", "no", "off"}


def _env_bool(env: Mapping[str, str], name: str, problems: list[str]) -> bool | None:
    raw = env.get(name)
    if raw is None or raw == "":
        return None
    if raw.strip().lower() in _TRUE:
        return True
    if raw.strip().lower() in _FALSE:
        return False
    problems.append(f"{name} must be true or false, got {raw!r}")
    return None


def from_dict(data: Mapping[str, Any], env: Mapping[str, str], base_dir: Path) -> Settings:
    problems = []
    for key in sorted(set(data) - _TOP_KEYS):
        if "token" in key.lower():
            problems.append(f"{key!r} does not belong in the file: the token comes from PAPERLESS_TOKEN")
        else:
            problems.append(f"unknown key {key!r}")
    mapping = None
    try:
        mapping = MappingConfig.from_dict(data.get("paperless", {}))
    except MappingError as exc:
        problems += exc.problems
    for key in ("dry_run", "demo", "require_user"):
        if key in data and not isinstance(data[key], bool):
            problems.append(f"{key} must be true or false")
    currency = data.get("default_currency", "EUR")
    if not (isinstance(currency, str) and len(currency) == 3 and currency.isalpha() and currency.isupper()):
        problems.append(f"default_currency must be an ISO code like EUR, got {currency!r}")
    dry_run_env, demo_env = _env_bool(env, "INVOICELESS_DRY_RUN", problems), _env_bool(env, "INVOICELESS_DEMO", problems)
    require_env = _env_bool(env, "INVOICELESS_REQUIRE_USER", problems)
    user_header = env.get("INVOICELESS_USER_HEADER") or data.get("user_header", "Remote-User")
    if not isinstance(user_header, str) or not user_header.replace("-", "").isalnum():
        problems.append(f"user_header must be a header name like Remote-User, got {user_header!r}")
    if problems:
        raise ConfigError(problems)
    database = Path(env.get("INVOICELESS_DATABASE") or data.get("database", "invoiceless.sqlite3"))
    if not database.is_absolute():
        database = base_dir / database
    return Settings(
        mapping=mapping, database=database, default_currency=currency,
        base_path=_base_path(str(env.get("INVOICELESS_BASE_PATH", data.get("base_path", "")))),
        dry_run=data.get("dry_run", True) if dry_run_env is None else dry_run_env,
        demo=data.get("demo", False) if demo_env is None else demo_env,
        require_user=data.get("require_user", True) if require_env is None else require_env,
        user_header=user_header,
        paperless_url=env.get("PAPERLESS_URL") or str(data.get("paperless_url", "")),
        paperless_public_url=(env.get("PAPERLESS_PUBLIC_URL") or str(data.get("paperless_public_url", ""))).rstrip("/"),
        paperless_token=env.get("PAPERLESS_TOKEN", ""))


def load(path: str | Path | None = None, env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    path = Path(path or env.get("INVOICELESS_CONFIG") or "invoiceless.toml")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError([f"{path} not found (INVOICELESS_CONFIG)"]) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError([f"{path}: {exc}"]) from exc
    return from_dict(data, env, path.resolve().parent)
