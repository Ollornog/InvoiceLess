"""Shared pytest setup.

test_repo.py is the repo hygiene script from repokit (stdlib only, exits on its own); scripts/check.sh runs it
directly, pytest must not import it as a test module.
"""
collect_ignore = ["test_repo.py"]
