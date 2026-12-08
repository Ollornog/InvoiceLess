"""The container image installs what the package declares: same dependency names, pins that satisfy it."""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _name(spec: str) -> str:
    return re.split(r"[<>=!~;\[ ]", spec, maxsplit=1)[0].strip().lower().replace("_", "-")


def test_image_requirements_match_the_package_dependencies():
    declared = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    pinned = [line for line in (ROOT / "docker/requirements.in").read_text().splitlines()
              if line.strip() and not line.startswith("#")]
    assert sorted(map(_name, declared)) == sorted(map(_name, pinned))
    floors = {_name(d): tuple(map(int, d.split(">=")[1].split("."))) for d in declared if ">=" in d}
    for line in pinned:
        version = tuple(map(int, line.split("==")[1].split(".")))
        assert version >= floors.get(_name(line), ()), f"{line} is below the floor in pyproject.toml"


def test_image_lock_is_hashed_and_covers_the_pins():
    lock = (ROOT / "docker/requirements.txt").read_text()
    for line in (ROOT / "docker/requirements.in").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            assert re.search(rf"^{re.escape(line.strip())} \\$", lock, re.M), f"{line} missing in the lock"
    blocks = re.split(r"\n(?=[a-z0-9])", lock.split("\n", 2)[2])   # one block per package after the head
    assert len(blocks) > 5
    for block in blocks:
        assert re.match(r"^[a-z0-9._-]+==\S+ \\$", block.splitlines()[0]), block.splitlines()[0]
        assert "--hash=sha256:" in block, f"no hash: {block.splitlines()[0]}"
