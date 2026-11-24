from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from minito_oscpose.formats import parse_animation

from tests.canonical import canonical_json


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "inputs"
GOLDEN_PATH = ROOT / "tests" / "golden" / "parser_baseline.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _manifest():
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


def test_parser_registry_reproduces_legacy_goldens():
    manifest = _manifest()
    assert manifest["manifest_version"] == 1
    assert len(manifest["entries"]) >= 8
    for name, entry in manifest["entries"].items():
        fixture = FIXTURE_DIR / name
        assert fixture.is_file(), f"missing fixture {name}"
        assert _sha256(fixture) == entry["input_sha256"], f"fixture changed: {name}"
        parsed = parse_animation(str(fixture))
        assert canonical_json(parsed) == json.dumps(
            entry["canonical"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ), f"canonical output changed: {name}"


def test_parser_output_is_deterministic():
    for fixture in sorted(FIXTURE_DIR.glob("*.anim")):
        assert canonical_json(parse_animation(str(fixture))) == canonical_json(
            parse_animation(str(fixture))
        )

