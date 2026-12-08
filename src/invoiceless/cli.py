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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"invoiceless {__version__}")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
