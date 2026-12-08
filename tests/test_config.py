from pathlib import Path

import pytest

from conftest import MAPPING
from invoiceless.config import ConfigError, from_dict, load

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "invoiceless.toml"


def test_example_file_loads_with_safe_defaults(tmp_path):
    s = load(EXAMPLE, env={"PAPERLESS_URL": "http://paperless.example.org", "PAPERLESS_TOKEN": "t"})
    assert s.dry_run is True and s.demo is False and s.base_path == ""
    assert s.database == EXAMPLE.parent / "invoiceless.sqlite3"
    assert s.mapping.invoice_document_types == ("Invoice",)
    assert s.paperless_token == "t" and "t'" not in repr(s).split("paperless_url")[1]


def test_environment_overrides_the_file(tmp_path):
    env = {"INVOICELESS_BASE_PATH": "invoiceless/", "INVOICELESS_DRY_RUN": "false", "INVOICELESS_DEMO": "1",
           "INVOICELESS_DATABASE": "/data/il.sqlite3", "PAPERLESS_URL": "http://p.example.org"}
    s = from_dict({"paperless": MAPPING, "paperless_url": "http://file.example.org"}, env, tmp_path)
    assert (s.base_path, s.dry_run, s.demo) == ("/invoiceless", False, True)
    assert s.database == Path("/data/il.sqlite3") and s.paperless_url == "http://p.example.org"


@pytest.mark.parametrize("data, env, needle", [
    ({"paperless": MAPPING, "api_token": "x"}, {}, "PAPERLESS_TOKEN"),
    ({"paperless": MAPPING, "dry_run": "no"}, {}, "dry_run must be true or false"),
    ({"paperless": MAPPING, "default_currency": "euro"}, {}, "ISO code"),
    ({"paperless": MAPPING}, {"INVOICELESS_DRY_RUN": "maybe"}, "INVOICELESS_DRY_RUN"),
    ({}, {}, "invoice_document_types is empty"),
    ({"paperless": MAPPING, "colour": 1}, {}, "unknown key 'colour'"),
])
def test_problems_are_reported(tmp_path, data, env, needle):
    with pytest.raises(ConfigError) as err:
        from_dict(data, env, tmp_path)
    assert any(needle in p for p in err.value.problems), err.value.problems


def test_missing_and_broken_files(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load(tmp_path / "nope.toml", env={})
    bad = tmp_path / "bad.toml"
    bad.write_text("dry_run = ", encoding="utf-8")
    with pytest.raises(ConfigError, match="bad.toml"):
        load(bad, env={})
    with pytest.raises(ConfigError, match="not found"):
        load(env={"INVOICELESS_CONFIG": str(tmp_path / "env.toml")})
