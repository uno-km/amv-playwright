# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Every place that states the version of this package must state the same one."""
import json
import re
from pathlib import Path

import amv_playwright

ROOT = Path(__file__).resolve().parents[1]


def _find(name, pattern):
    path = ROOT / name
    return re.findall(pattern, path.read_text(encoding="utf-8"), re.M) if path.exists() else []


def test_all_version_strings_agree():
    declared = _find("pyproject.toml", r'^version = "([^"]+)"')
    assert len(declared) == 1
    found = {"amv_playwright.__version__": amv_playwright.__version__}
    for value in _find("amv_playwright/__init__.py", r'^__version__ = "([^"]+)"'):
        found.setdefault("amv_playwright/__init__.py", value)
        assert value == declared[0]
    for name in ("package.json", "npm/package.json"):
        if (ROOT / name).exists():
            found[name] = json.loads((ROOT / name).read_text(encoding="utf-8"))["version"]
    for value in _find("setup.py", r'^\s*version="([^"]+)"'):
        found["setup.py"] = value
    for value in _find("CITATION.cff", r"^version: *(\S+)"):
        found["CITATION.cff"] = value
    assert {k: v for k, v in found.items() if v != declared[0]} == {}


def test_scripts_have_unix_line_endings():
    """A CRLF in a shell script or after "#!" makes the program fail on Android and Linux."""
    bad = []
    for path in (ROOT / "amv_playwright").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts and "node_modules" not in path.parts:
            data = path.read_bytes()
            if (path.suffix == ".sh" or data[:2] == b"#!") and b"\r\n" in data:
                bad.append(str(path.relative_to(ROOT)))
    assert bad == []
