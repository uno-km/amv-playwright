# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Code that only runs after an error must not fail itself."""
import subprocess
import sys

import pytest

pyflakes = pytest.importorskip("pyflakes")


def test_no_module_uses_an_undefined_name():
    from pathlib import Path
    package = Path(__file__).resolve().parents[1] / "amv_playwright"
    done = subprocess.run([sys.executable, "-m", "pyflakes", str(package)], capture_output=True, text=True)
    assert [line for line in done.stdout.splitlines() if "undefined name '" in line] == []
