"""Command line entry point (`invoiceless`)."""
from __future__ import annotations

import argparse
import sys

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="invoiceless",
        description="Match bank statement transactions against open invoices in Paperless-ngx.",
    )
    parser.add_argument("--version", action="version", version=f"invoiceless {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("version", help="print the version and exit")
    serve = sub.add_parser("serve", help="run the web interface")
    serve.add_argument("--config", help="TOML file (default: INVOICELESS_CONFIG or ./invoiceless.toml)")
    serve.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8400, help="port (default 8400)")
    check = sub.add_parser("check-config", help="load the configuration and resolve it against Paperless")
    check.add_argument("--config", help="TOML file (default: INVOICELESS_CONFIG or ./invoiceless.toml)")
    return parser


def _settings(path: str | None):
    from .config import ConfigError, load
    try:
        return load(path)
    except ConfigError as exc:
        for problem in exc.problems:
            print(f"configuration: {problem}", file=sys.stderr)
        return None


def _serve(args: argparse.Namespace) -> int:
    settings = _settings(args.config)
    if settings is None:
        return 2
    import uvicorn

    from .web.app import create_app
    # proxy_headers off: the client address is not used for decisions, and the gateway in front decides who
    # gets in. The sub-path (base_path) is handled by the app itself, with or without a stripping proxy.
    uvicorn.run(create_app(settings), host=args.host, port=args.port, proxy_headers=False, log_level="info")
    return 0


def _check_config(args: argparse.Namespace) -> int:
    settings = _settings(args.config)
    if settings is None:
        return 2
    from .paperless.client import PaperlessClient, PaperlessError
    from .paperless.mapping import MappingError, resolve
    try:
        mapping = resolve(PaperlessClient(settings.paperless_url, settings.paperless_token), settings.mapping)
    except (PaperlessError, MappingError) as exc:
        print(f"paperless: {exc}", file=sys.stderr)
        return 1
    print(f"invoice document types: {list(mapping.invoice_document_type_ids)}")
    print(f"custom fields: {mapping.field_ids}")
    print(f"tags: {mapping.tag_ids}")
    print(f"dry run: {settings.dry_run}, demo: {settings.demo}, base path: {settings.base_path or '/'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"invoiceless {__version__}")
        return 0
    if args.command == "serve":
        return _serve(args)
    if args.command == "check-config":
        return _check_config(args)
    parser.print_help()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
