# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Console scripts, installer, crawl and control commands when something is wrong. Nothing is installed or launched."""
import asyncio
import importlib
import logging
import os
import subprocess
import sys
from contextlib import asynccontextmanager

import pytest

import amv_playwright
from amv_playwright import __main__ as cli, installer, patcher, reaper
from amv_playwright.exceptions import InstallationError, StorageExhaustionError

SCRIPTS = {
    "install": (installer, "install_command", "run_installation_pipeline"),
    "doctor": (installer, "doctor_command", "doctor"),
    "patch": (patcher, "patch_command", "cli_patch_core_bundle"),
    "reap": (reaper, "reap_command", "cli_reap_orphans"),
}


@pytest.mark.parametrize("name", SCRIPTS)
def test_help_does_not_run_the_command(monkeypatch, capsys, name):
    module, script, action = SCRIPTS[name]
    monkeypatch.setattr(module, action, lambda *a, **k: pytest.fail(f"--help ran {action}"))
    monkeypatch.setattr("sys.argv", [f"amv-playwright-{name}", "--help"])
    with pytest.raises(SystemExit) as stop:
        getattr(module, script)()
    assert stop.value.code == 0
    assert "usage:" in capsys.readouterr().out


@pytest.mark.parametrize("name", SCRIPTS)
def test_ctrl_c_exits_130(monkeypatch, name):
    module, script, action = SCRIPTS[name]

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(module, action, interrupted)
    assert getattr(module, script)([]) == 130


def test_the_declared_scripts_are_these():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for name, (module, script, _) in SCRIPTS.items():
        target = f'amv-playwright-{name}'
        for file in ("pyproject.toml", "setup.py"):
            text = (root / file).read_text(encoding="utf-8")
            assert f"{module.__name__}:{script}" in text, (file, target)


@pytest.mark.parametrize("run", [
    lambda: installer.install_command([]),
    lambda: cli.main(["install"]),
])
def test_installation_error_is_the_report_without_traceback(monkeypatch, capsys, run):
    def fail(version=None):
        raise InstallationError("REPORT: no network")

    monkeypatch.setattr(installer, "run_installation_pipeline", fail)
    monkeypatch.setattr(cli, "run_installation_pipeline", fail)
    assert run() == 1
    err = capsys.readouterr().err
    assert "REPORT: no network" in err and "Traceback" not in err


def test_install_passes_the_playwright_version(monkeypatch):
    seen = []
    monkeypatch.setattr(installer, "run_installation_pipeline", lambda version=None: seen.append(version))
    monkeypatch.setattr(cli, "run_installation_pipeline", lambda version=None: seen.append(version))
    assert installer.install_command(["--version", "1.49.0"]) == 0
    assert cli.main(["install", "--version", "1.50.0"]) == 0
    assert seen == ["1.49.0", "1.50.0"]


def test_amv_playwright_doctor_exits_1_when_unhealthy(monkeypatch):
    monkeypatch.setattr(cli, "doctor", lambda: False)
    assert cli.main(["doctor"]) == 1
    monkeypatch.setattr(cli, "doctor", lambda: True)
    assert cli.main(["doctor"]) == 0


def test_low_storage_gives_a_report_with_harmless_advice(monkeypatch):
    def full(min_mb=None):
        raise StorageExhaustionError("5MB available")

    monkeypatch.setattr(installer, "is_termux", lambda: True)
    monkeypatch.setattr(installer, "check_preflight_storage", full)
    with pytest.raises(InstallationError) as report:
        installer.run_installation_pipeline()
    assert "pkg clean" in str(report.value)
    assert "rm -rf" not in str(report.value)


def test_storage_error_message_has_no_rm_rf(monkeypatch, tmp_path):
    from amv_playwright import platform
    with pytest.raises(StorageExhaustionError) as error:
        platform.check_preflight_storage(str(tmp_path), min_mb=10**12)
    assert "rm -rf" not in str(error.value)


def test_pkg_output_is_shown_and_a_failed_attempt_has_a_reason(monkeypatch, capsys):
    calls = []

    class Failed:
        returncode = 100

    def mock_run(cmd, **kwargs):
        calls.append(kwargs)
        return Failed()

    monkeypatch.setattr("shutil.which", lambda name: "/mock/pkg" if name == "pkg" else None)
    monkeypatch.setattr("subprocess.run", mock_run)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    with pytest.raises(InstallationError):
        installer.install_system_dependencies()
    assert not [k for k in calls if {"capture_output", "stdout", "stderr"} & set(k)]
    assert "exit code 100" in capsys.readouterr().out


class _Page:
    def __init__(self, goto_error=None, selector_error=None):
        self.goto_error, self.selector_error = goto_error, selector_error

    async def goto(self, url, **kwargs):
        if self.goto_error:
            raise self.goto_error

    async def wait_for_selector(self, selector, **kwargs):
        raise self.selector_error


def _fake_browser(monkeypatch, page):
    closed = []

    class Browser:
        async def new_page(self):
            return page

        async def close(self):
            closed.append(True)

    @asynccontextmanager
    async def playwright():
        yield object()

    async def launch(instance, **kwargs):
        return Browser()

    monkeypatch.setattr(amv_playwright, "async_playwright_termux", playwright)
    monkeypatch.setattr(amv_playwright, "launch", launch)
    return closed


@pytest.mark.parametrize("page,argv,status", [
    (_Page(goto_error=RuntimeError("net::ERR_NAME_NOT_RESOLVED\nCall log:\n  - x")), [], 1),
    (_Page(goto_error=TimeoutError()), [], 1),
    (_Page(selector_error=TimeoutError("Timeout exceeded\nCall log")), ["-s", "#nope"], 1),
    (_Page(goto_error=KeyboardInterrupt()), [], 130),
])
def test_crawl_failure_is_one_line(monkeypatch, capsys, page, argv, status):
    closed = _fake_browser(monkeypatch, page)
    assert cli.main(["crawl", "http://no.such.host.invalid", *argv]) == status
    assert len(capsys.readouterr().err.strip().splitlines()) == 1
    assert closed == [True]


def test_a_failed_launch_is_not_also_logged_as_error(monkeypatch, caplog):
    from unittest.mock import MagicMock
    from amv_playwright.browser import launch_sync

    monkeypatch.setattr("amv_playwright.browser.is_termux", lambda: False)
    mock_playwright = MagicMock()
    mock_playwright.chromium.launch.side_effect = RuntimeError("no browser")
    with caplog.at_level(logging.WARNING), pytest.raises(RuntimeError):
        launch_sync(mock_playwright)
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


@pytest.fixture
def control(tmp_path):
    ameva = pytest.importorskip("ameva_component")
    module = importlib.import_module("amv_playwright.control")
    ctl = module.PlaywrightControl()
    ctl._inst_reg = ameva.InstanceRegistry(ctl.COMPONENT_ID, registry_dir=tmp_path)
    written = []
    ctl._state_file.write = written.append
    ctl.written = written
    return ctl


@pytest.mark.parametrize("call", [
    lambda c: c.start_instance({}),
    lambda c: c.drain_instance("browser-1"),
])
def test_instance_start_and_drain_are_refused_with_a_reason(control, call):
    from ameva_component import OperationNotSupported

    with pytest.raises(OperationNotSupported) as refused:
        asyncio.run(call(control))
    assert "starts none of its own" in str(refused.value)
    assert control._inst_reg.list_all() == []


def test_instance_start_command_reports_not_supported(capsys):
    pytest.importorskip("ameva_component")
    from amv_playwright.cli_protocol import main

    with pytest.raises(SystemExit) as stop:
        main(["instance", "start", "--json"])
    assert stop.value.code == 1
    assert "OPERATION_NOT_SUPPORTED" in capsys.readouterr().out


def test_stopping_one_of_two_old_records_writes_the_state(control, monkeypatch):
    """Earlier versions registered records; stopping one failed with "too many values to unpack"."""
    from ameva_component import ControlMode, InstanceState, InstanceStatus

    monkeypatch.setenv("PLAYWRIGHT_CHROMIUM_PATH", sys.executable)  # the state names a browser; none is started
    for name in ("a", "b"):
        control._inst_reg.register(InstanceStatus(
            instance_id=name, component_id=control.COMPONENT_ID, model_id="chromium",
            state=InstanceState.HOT, active_jobs=0, queue_depth=0, max_concurrency=1,
            backend="chromium", started_at=0.0, last_heartbeat=0.0, last_error=None,
            control_mode=ControlMode.SUBPROCESS,
        ))
    assert asyncio.run(control.stop_instance("a"))["state"] == InstanceState.STOPPED.value
    assert control.written and "ready" in control.written[-1]


@pytest.mark.parametrize("name", SCRIPTS)
def test_ctrl_c_is_not_hidden_by_the_error_of_the_dead_browser(monkeypatch, capsys, name):
    module, script, action = SCRIPTS[name]

    def interrupted(*args, **kwargs):
        try:
            raise KeyboardInterrupt()
        finally:
            raise RuntimeError("Target page, context or browser has been closed")

    monkeypatch.setattr(module, action, interrupted)
    assert getattr(module, script)([]) == 130
    assert "closed" not in capsys.readouterr().err


@pytest.mark.parametrize("name", SCRIPTS)
def test_other_errors_are_not_taken_for_an_interruption(monkeypatch, name):
    module, script, action = SCRIPTS[name]

    def broken(*args, **kwargs):
        raise RuntimeError("something else")

    monkeypatch.setattr(module, action, broken)
    with pytest.raises(RuntimeError, match="something else"):
        getattr(module, script)([])

CTRL_C_UNDER_ASYNCIO = """
import asyncio, signal, sys
from amv_playwright import __main__ as cli
from amv_playwright.reaper import ProcessReaper

async def crawl():
    ProcessReaper._install_hooks_if_needed()  # as launch() does inside asyncio.run()
    try:
        signal.raise_signal(signal.SIGINT)
        await asyncio.sleep(5)
    finally:
        raise RuntimeError("Browser.close: Connection closed while reading from the driver")

cli.cli_crawl = lambda **kwargs: asyncio.run(crawl())
sys.exit(cli.main(["crawl", "http://example.invalid/"]))
"""


def test_ctrl_c_while_crawl_runs_exits_130():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    done = subprocess.run([sys.executable, "-c", CTRL_C_UNDER_ASYNCIO], cwd=root, capture_output=True, text=True, timeout=60)
    assert done.returncode == 130, done.stderr
    assert done.stderr.strip() == "[-] Interrupted."
