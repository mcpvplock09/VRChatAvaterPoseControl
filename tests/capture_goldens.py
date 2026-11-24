#!/usr/bin/env python3
"""Capture canonical parser goldens from whatever implementation is importable.

Run before the parser refactor with the legacy modules, then re-run after the
refactor to verify the new package produces identical canonical output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from canonical import canonical_json


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FIXTURES = [
    "unity_cute_peace.anim",
    "unity_model_hip_sway.anim",
    "unity_json_pose.json",
    "mmd_energetic_stage.vmd",
    "mmd_kawaii_heart.vpd",
    "mixamo_cheerful_wave.fbx",
    "mixamo_static_ascii.fbx",
    "mixamo_rhythm_groove.bvh",
]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "golden" / "parser_baseline.json"),
    )
    parser.add_argument(
        "--module",
        default="minito_oscpose.formats",
        help="module that exposes parse_unity_anim_file()",
    )
    args = parser.parse_args()

    module = __import__(args.module, fromlist=["parse_unity_anim_file"])
    parse_fn = getattr(module, "parse_unity_anim_file")

    root = Path(__file__).resolve().parent
    fixture_dir = root / "fixtures" / "inputs"
    payload = {"manifest_version": 1, "entries": {}}
    for name in FIXTURES:
        path = fixture_dir / name
        if not path.is_file():
            print(f"missing fixture: {path}", file=sys.stderr)
            return 2
        parsed = parse_fn(str(path), use_cache=False)
        payload["entries"][name] = {
            "input_sha256": _sha256(path),
            "canonical": json.loads(canonical_json(parsed)),
        }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

