# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
import hashlib
import io
import json
import pytest
from unittest.mock import MagicMock
from amv_playwright.installer import (
    resolve_latest_compatible_version,
    fetch_pypi_wheel_info,
    install_system_dependencies,
    install_playwright_wheel,
    doctor,
    DEFAULT_PLAYWRIGHT_VERSION,
)
from amv_playwright.exceptions import InstallationError

def test_resolve_latest_compatible_version_success(monkeypatch):
    fake_data = json.dumps({"info": {"version": "1.65.0"}}).encode("utf-8")
    
    class FakeResponse:
        status = 200
        def read(self):
            return fake_data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=10: FakeResponse())
    assert resolve_latest_compatible_version() == "1.65.0"

def test_resolve_latest_compatible_version_fallback_emits_warning(monkeypatch):
    def mock_urlopen_fail(req, timeout=10):
        raise ConnectionError("PyPI unreachable")

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen_fail)
    with pytest.warns(RuntimeWarning) as warning_info:
        ver = resolve_latest_compatible_version()
    assert ver == DEFAULT_PLAYWRIGHT_VERSION
    assert "Could not query PyPI" in str(warning_info[0].message)

def test_fetch_pypi_wheel_info_default_uses_verified_lts(monkeypatch):
    fake_data = json.dumps({
        "urls": [
            {
                "filename": "playwright-1.48.0-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
                "url": "https://fake.pypi/playwright-1.48.0.whl",
            }
        ]
    }).encode("utf-8")

    class FakeResponse:
        status = 200
        def read(self):
            return fake_data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    monkeypatch.setattr("amv_playwright.installer.get_cpu_architecture", lambda: "aarch64")
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=15: FakeResponse())

    url, filename, version = fetch_pypi_wheel_info()
    assert url == "https://fake.pypi/playwright-1.48.0.whl"
    assert "aarch64" in filename
    assert version == "1.48.0"

def test_fetch_pypi_wheel_info_latest_flag(monkeypatch):
    fake_data = json.dumps({
        "urls": [
            {
                "filename": "playwright-1.62.0-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
                "url": "https://fake.pypi/playwright-1.62.0.whl",
            }
        ]
    }).encode("utf-8")

    class FakeResponse:
        status = 200
        def read(self):
            return fake_data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    monkeypatch.setattr("amv_playwright.installer.get_cpu_architecture", lambda: "aarch64")
    monkeypatch.setattr("amv_playwright.installer.resolve_latest_compatible_version", lambda: "1.62.0")
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=15: FakeResponse())

    url, filename, version = fetch_pypi_wheel_info(version="latest")
    assert version == "1.62.0"

def test_install_system_dependencies_pkg_missing(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda cmd: None)
    with pytest.raises(InstallationError) as exc_info:
        install_system_dependencies()
    assert "pkg' package manager was not found" in str(exc_info.value)

def test_install_system_dependencies_success(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda cmd: "/data/data/com.termux/files/usr/bin/pkg" if cmd == "pkg" else None)
    
    executed_cmds = []
    class FakeProc:
        returncode = 0
        stdout = "Installed"
        stderr = ""

    def mock_run(cmd, *args, **kwargs):
        executed_cmds.append(cmd)
        return FakeProc()

    monkeypatch.setattr("subprocess.run", mock_run)
    
    # 1. Default: Phase 1 (x11-repo + update) + Phase 2 (chromium, nodejs, python-greenlet, procps, termux-api)
    install_system_dependencies()
    assert len(executed_cmds) == 3
    assert "x11-repo" in executed_cmds[0]
    assert "update" in executed_cmds[1]
    pkg_cmd = executed_cmds[2]
    assert "chromium" in pkg_cmd
    assert "nodejs" in pkg_cmd
    assert "python-greenlet" in pkg_cmd
    assert "procps" in pkg_cmd
    assert "termux-api" in pkg_cmd
    assert "clang" not in pkg_cmd

    # 2. With build tools: includes clang, make
    executed_cmds.clear()
    install_system_dependencies(include_build_tools=True)
    assert len(executed_cmds) == 3
    pkg_cmd_with_build = executed_cmds[2]
    assert "clang" in pkg_cmd_with_build
    assert "make" in pkg_cmd_with_build



def test_doctor_healthy(monkeypatch):
    monkeypatch.setattr("amv_playwright.installer.is_termux", lambda: True)
    monkeypatch.setattr("amv_playwright.installer.check_preflight_storage", lambda: 500)
    monkeypatch.setattr("amv_playwright.installer.get_cpu_architecture", lambda: "aarch64")
    monkeypatch.setattr("amv_playwright.installer.find_node_binary", lambda: "/mock/node")
    monkeypatch.setattr("amv_playwright.installer.find_chromium_binary", lambda: "/mock/chromium")
    monkeypatch.setattr("amv_playwright.installer.locate_playwright_package_dir", lambda: "/mock/playwright")
    monkeypatch.setattr("amv_playwright.installer.is_core_bundle_patched", lambda: True)

    assert doctor() is True

def test_doctor_unhealthy_when_binary_missing(monkeypatch):
    from amv_playwright.exceptions import BinaryNotFoundError

    monkeypatch.setattr("amv_playwright.installer.is_termux", lambda: True)
    monkeypatch.setattr("amv_playwright.installer.check_preflight_storage", lambda: 500)
    monkeypatch.setattr("amv_playwright.installer.get_cpu_architecture", lambda: "aarch64")
    monkeypatch.setattr("amv_playwright.installer.find_node_binary", lambda: "/mock/node")
    
    def mock_find_chrome():
        raise BinaryNotFoundError("Chromium not found")
    monkeypatch.setattr("amv_playwright.installer.find_chromium_binary", mock_find_chrome)
    monkeypatch.setattr("amv_playwright.installer.locate_playwright_package_dir", lambda: "/mock/playwright")
    monkeypatch.setattr("amv_playwright.installer.is_core_bundle_patched", lambda: True)

    assert doctor() is False

WHEEL_BYTES = b"wheel bytes"

def _fake_download(monkeypatch, digests):
    """PyPI answers with `digests` for a wheel whose content is WHEEL_BYTES; returns the pip calls."""
    info = json.dumps({"urls": [{
        "filename": "playwright-1.48.0-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.whl",
        "url": "https://fake.pypi/playwright.whl",
        "digests": digests,
    }]}).encode("utf-8")

    class Response(io.BytesIO):
        status = 200

    def urlopen(req, timeout=None):
        return Response(WHEEL_BYTES if req.full_url.endswith(".whl") else info)

    calls = []

    def run(cmd, *args, **kwargs):
        calls.append(cmd)
        return MagicMock(returncode=0)

    monkeypatch.setattr("amv_playwright.installer.get_cpu_architecture", lambda: "aarch64")
    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr("subprocess.run", run)
    return calls

def test_wheel_with_matching_sha256_is_installed(monkeypatch):
    calls = _fake_download(monkeypatch, {"sha256": hashlib.sha256(WHEEL_BYTES).hexdigest()})
    install_playwright_wheel()
    assert len(calls) == 1 and "install" in calls[0]

@pytest.mark.parametrize("digests", [{"sha256": "0" * 64}, {}])
def test_wheel_without_matching_sha256_is_not_installed(monkeypatch, digests):
    calls = _fake_download(monkeypatch, digests)
    with pytest.raises(InstallationError) as exc_info:
        install_playwright_wheel()
    assert "sha256" in str(exc_info.value)
    assert calls == []

def test_package_manager_runs_without_time_limit(monkeypatch):
    # A time limit ends the pkg script only: apt keeps the lock and every retry fails.
    monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/" + cmd if cmd in ("pkg", "apt-get") else None)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    calls = []

    def run(cmd, *args, **kwargs):
        calls.append(kwargs)
        return MagicMock(returncode=0 if len(calls) > 3 else 1)

    monkeypatch.setattr("subprocess.run", run)
    install_system_dependencies()
    assert len(calls) == 4  # x11-repo, update, pkg install (fails), apt-get --fix-missing
    assert all("timeout" not in kwargs for kwargs in calls)
