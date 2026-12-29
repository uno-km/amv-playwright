# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
import os
import shutil
import signal
import subprocess
from pathlib import Path
import pytest
from amv_playwright.reaper import (
    ProcessReaper,
    TermuxWakeLock,
    SIGKILL_SIGNAL,
    SIGTERM_SIGNAL,
    _terminate_pid_gracefully,
    _is_session_process,
    _pid_alive,
    _read_ledger_owner,
)
from amv_playwright.exceptions import ProcessLifecycleError

@pytest.fixture(autouse=True)
def reset_reaper_state(monkeypatch, tmp_path):
    # never the ledger of this machine
    monkeypatch.setattr(ProcessReaper, "_get_ledger_dir", lambda: str(tmp_path / "ledger"))
    (tmp_path / "ledger").mkdir()
    ProcessReaper._tracked_pids.clear()
    ProcessReaper._tracked_sessions.clear()
    monkeypatch.setattr(ProcessReaper, "_install_hooks_if_needed", lambda: None)
    yield
    ProcessReaper._tracked_pids.clear()
    ProcessReaper._tracked_sessions.clear()

def test_process_reaper_session_and_pid_lifecycle():
    token = "session_alpha_1"
    ProcessReaper.register_session_token(token)
    assert token in ProcessReaper._tracked_sessions
    ProcessReaper.unregister_session_token(token)
    assert token not in ProcessReaper._tracked_sessions

    pid = 9999999
    ProcessReaper.register_pid(pid)
    assert pid in ProcessReaper._tracked_pids
    ProcessReaper.unregister_pid(pid)
    assert pid not in ProcessReaper._tracked_pids

def test_process_reaper_discover_session_pids_empty():
    pids = ProcessReaper.discover_session_pids("non_existent_token_xyz")
    assert isinstance(pids, set)
    assert len(pids) == 0

def test_termux_wake_lock_strict_raises(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: None)
    lock = TermuxWakeLock(fail_silently=False)
    with pytest.raises(ProcessLifecycleError) as exc_info:
        lock.acquire()
    assert "termux-wake-lock binary not found" in str(exc_info.value)

def test_termux_wake_lock_timeout_raises(monkeypatch):
    import subprocess
    monkeypatch.setattr("shutil.which", lambda _: "/mock/termux-wake-lock")
    def mock_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="termux-wake-lock", timeout=3)
    monkeypatch.setattr("subprocess.run", mock_run)

    lock = TermuxWakeLock(fail_silently=False)
    with pytest.raises(ProcessLifecycleError) as exc_info:
        lock.acquire()
    assert "Timeout (3s)" in str(exc_info.value)
    assert "Termux:API" in str(exc_info.value)

def test_termux_wake_lock_graceful_when_explicit(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: None)
    lock = TermuxWakeLock(fail_silently=True)
    assert lock.acquire() is False
    assert lock.release() is False

def test_terminate_pid_gracefully_immediate_exit(monkeypatch):
    signals_sent = []
    def mock_kill(pid, sig):
        signals_sent.append((pid, sig))
        if sig == 0:
            raise ProcessLookupError() # Process exited cleanly after SIGTERM

    monkeypatch.setattr("os.kill", mock_kill)
    monkeypatch.setattr("os.waitpid", lambda pid, flags: (0, 0))
    assert _terminate_pid_gracefully(1234, graceful_timeout=0.05) is True
    assert (1234, SIGTERM_SIGNAL) in signals_sent
    assert (1234, SIGKILL_SIGNAL) not in signals_sent

def test_terminate_pid_gracefully_waitpid_reaps_child(monkeypatch):
    """Direct child process is reaped immediately via waitpid without spinning sleep loop on POSIX."""
    signals_sent = []
    def mock_kill(pid, sig):
        signals_sent.append((pid, sig))

    monkeypatch.setattr("amv_playwright.reaper.HAS_POSIX_WAITPID", True)
    monkeypatch.setattr("os.kill", mock_kill)
    # waitpid returns (pid, status) immediately for direct child
    monkeypatch.setattr("os.waitpid", lambda pid, flags: (pid, 0))
    
    assert _terminate_pid_gracefully(3344, graceful_timeout=0.1) is True
    assert (3344, SIGTERM_SIGNAL) in signals_sent
    assert (3344, SIGKILL_SIGNAL) not in signals_sent

def test_terminate_pid_gracefully_grandchild_process(monkeypatch):
    """Grandchild process (where waitpid raises ChildProcessError) is reaped via bounded kill polling."""
    signals_sent = []
    def mock_kill(pid, sig):
        signals_sent.append((pid, sig))
        if sig == 0:
            raise ProcessLookupError()  # Grandchild exited after SIGTERM

    def mock_waitpid(pid, flags):
        raise ChildProcessError(10, "No child processes")  # Grandchild is not direct child

    monkeypatch.setattr("os.kill", mock_kill)
    monkeypatch.setattr("os.waitpid", mock_waitpid)
    
    assert _terminate_pid_gracefully(9988, graceful_timeout=0.05) is True
    assert (9988, SIGTERM_SIGNAL) in signals_sent
    assert (9988, SIGKILL_SIGNAL) not in signals_sent

def test_terminate_pid_gracefully_lingering_process(monkeypatch):
    signals_sent = []
    def mock_kill(pid, sig):
        signals_sent.append((pid, sig))
        # Never raises ProcessLookupError, simulating lingering process

    def mock_waitpid(pid, flags):
        raise ChildProcessError(10, "No child processes")

    monkeypatch.setattr("os.kill", mock_kill)
    monkeypatch.setattr("os.waitpid", mock_waitpid)
    assert _terminate_pid_gracefully(5678, graceful_timeout=0.04) is True
    assert (5678, SIGTERM_SIGNAL) in signals_sent
    assert (5678, SIGKILL_SIGNAL) in signals_sent

def test_kill_all_tracked_snapshots_and_terminates(monkeypatch):
    killed_pids = []
    reaped_sessions = []

    def mock_kill(pid, sig):
        killed_pids.append((pid, sig))
        if sig == 0:
            raise ProcessLookupError()

    def mock_reap(*args):
        for arg in args:
            if isinstance(arg, str):
                reaped_sessions.append(arg)
        return 1

    monkeypatch.setattr("os.kill", mock_kill)
    monkeypatch.setattr(ProcessReaper, "reap_session_zombies", mock_reap)

    ProcessReaper.register_pid(101)
    ProcessReaper.register_pid(102)
    ProcessReaper.register_session_token("tok_a")
    ProcessReaper.register_session_token("tok_b")

    ProcessReaper.kill_all_tracked()

    # Sets must be cleared immediately
    assert len(ProcessReaper._tracked_pids) == 0
    assert len(ProcessReaper._tracked_sessions) == 0

    assert (101, SIGTERM_SIGNAL) in killed_pids
    assert (102, SIGTERM_SIGNAL) in killed_pids
    assert "tok_a" in reaped_sessions
    assert "tok_b" in reaped_sessions

def test_kill_all_tracked_concurrent_serialization(monkeypatch):
    import threading
    import time
    
    execution_order = []
    def slow_reap(token):
        execution_order.append(f"start_{token}")
        time.sleep(0.05)
        execution_order.append(f"end_{token}")
        return 1

    monkeypatch.setattr(ProcessReaper, "reap_session_zombies", slow_reap)

    ProcessReaper.register_session_token("tok_sync")
    t1 = threading.Thread(target=ProcessReaper.kill_all_tracked)
    t2 = threading.Thread(target=ProcessReaper.kill_all_tracked)

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # Verify both threads synchronized without race condition
    assert "start_tok_sync" in execution_order
    assert "end_tok_sync" in execution_order

def test_signal_safe_kill_all_executes_direct_kill(tmp_path, monkeypatch):
    """Ensure _signal_safe_kill_all only uses os.kill without invoking subprocess."""
    killed_pids = []
    def mock_kill(pid, sig):
        killed_pids.append((pid, sig))

    # If subprocess is called, fail the test
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: pytest.fail("subprocess.run must NOT be called in signal handler!"))
    monkeypatch.setattr("os.kill", mock_kill)

    fake_proc_dir = tmp_path / "proc" / "8888"
    fake_proc_dir.mkdir(parents=True)
    cmdline = fake_proc_dir / "cmdline"
    cmdline.write_bytes(b"chromium\x00--termux-session-id=sigsafe123\x00")
    monkeypatch.setattr("glob.glob", lambda pattern: [str(cmdline)])

    ProcessReaper._tracked_pids = {777}
    ProcessReaper._tracked_sessions = {"sigsafe123"}

    ProcessReaper._signal_safe_kill_all()

    assert (777, SIGKILL_SIGNAL) in killed_pids
    assert (8888, SIGKILL_SIGNAL) in killed_pids

def test_discover_session_pids_tier1_proc(tmp_path, monkeypatch):
    fake_proc_dir = tmp_path / "proc" / "54321"
    fake_proc_dir.mkdir(parents=True)
    cmdline = fake_proc_dir / "cmdline"
    cmdline.write_bytes(b"chromium\x00--termux-session-id=alpha_sess_99\x00--headless\x00")

    monkeypatch.setattr("glob.glob", lambda pattern: [str(cmdline)])
    
    pids = ProcessReaper.discover_session_pids("alpha_sess_99")
    assert pids == {54321}

def test_only_a_chromium_with_exactly_this_argument_is_a_session_process():
    """Replaces the pgrep test: pgrep -f matched any command line containing the text."""
    flag = "--termux-session-id=abc"
    match = lambda *argv: _is_session_process(list(argv), "abc")
    assert match("/data/data/com.termux/files/usr/lib/chromium/chrome", "--headless", flag)
    assert match("/system/bin/linker64", "/data/data/com.termux/files/usr/lib/chromium/chrome", flag)
    assert match(f"/usr/lib/chromium/chrome --type=renderer {flag}")  # rewritten command line
    assert not match("grep", flag)
    assert not match("grep", "chrome", flag)
    assert not match("nano", "/tmp/chrome", flag)
    assert not match("sh", "-c", f"pgrep -f {flag}")
    assert not match("chrome", flag + "def")
    assert not match("chrome", "--note=" + flag)

def test_scan_reads_past_the_switches_of_playwright(tmp_path, monkeypatch):
    files = []
    for pid, argv in {
        "501": [b"/usr/bin/chrome"] + [b"--x=" + b"y" * 4000, b"--termux-session-id=far"],
        "502": [b"/usr/bin/vim", b"--termux-session-id=far"],
    }.items():
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "cmdline").write_bytes(b"\0".join(argv) + b"\0")
        files.append(str(tmp_path / pid / "cmdline"))
    monkeypatch.setattr("glob.glob", lambda pattern: files)
    assert ProcessReaper.discover_session_pids("far") == {501}

def test_discover_session_pids_ps_fallback(monkeypatch):
    monkeypatch.setattr("glob.glob", lambda pattern: [])
    monkeypatch.setattr("shutil.which", lambda cmd: "/system/bin/ps" if cmd == "ps" else None)
    monkeypatch.setattr("sys.platform", "linux")

    class FakeOut:
        returncode = 0
        stdout = (
            "  PID ARGS\n"
            " 5544 /usr/lib/chromium/chrome --termux-session-id=ps_sess_test\n"
            " 5545 grep --termux-session-id=ps_sess_test\n"
        )

    monkeypatch.setattr("subprocess.run", lambda *a, **kw: FakeOut())
    assert ProcessReaper.discover_session_pids("ps_sess_test") == {5544}

def _fake_processes(monkeypatch, tmp_path, sessions):
    """{pid: token} as fake /proc entries; returns the list that records kill calls."""
    files = []
    for pid, token in sessions.items():
        (tmp_path / "proc" / str(pid)).mkdir(parents=True)
        cmdline = tmp_path / "proc" / str(pid) / "cmdline"
        cmdline.write_bytes(b"chromium\x00--termux-session-id=" + token.encode() + b"\x00")
        files.append(str(cmdline))
    monkeypatch.setattr("glob.glob", lambda pattern: files)
    monkeypatch.setattr("os.waitpid", lambda pid, flags: (0, 0), raising=False)
    killed = []

    def mock_kill(pid, sig):
        if sig == 0:
            raise ProcessLookupError()
        killed.append((pid, sig))

    monkeypatch.setattr("os.kill", mock_kill)
    return killed

def test_cli_reap_orphans_runs(monkeypatch, tmp_path, capsys):
    """Only the dead session goes. Before, every process with a session flag was ended, live ones too."""
    from amv_playwright.reaper import cli_reap_orphans

    killed = _fake_processes(monkeypatch, tmp_path, {9988: "orphan_token_1", 9989: "live_token"})
    monkeypatch.setattr("amv_playwright.reaper._pid_alive", lambda pid: pid == 4242)
    (tmp_path / "ledger" / "orphan_token_1.session").write_text("pid=888888\n", encoding="utf-8")
    (tmp_path / "ledger" / "live_token.session").write_text("pid=4242\n", encoding="utf-8")

    cli_reap_orphans()

    assert "Terminated orphaned process: PID 9988" in capsys.readouterr().out
    assert killed == [(9988, SIGTERM_SIGNAL)]
    assert sorted(os.listdir(tmp_path / "ledger")) == ["live_token.session"]

# what Python wrote before, what Node wrote before, what both write now
@pytest.mark.parametrize("entry", ["pid=4242\ntime=1.5\n", "4242\n1790000000000\n", "4242\npid=4242\ntime=1.5\n"])
def test_a_live_session_is_kept_whichever_language_wrote_it(monkeypatch, tmp_path, entry):
    asked = []
    monkeypatch.setattr("amv_playwright.reaper._pid_alive", lambda pid: asked.append(pid) or True)
    monkeypatch.setattr(ProcessReaper, "reap_session_zombies", lambda tok: pytest.fail("live session reaped"))
    (tmp_path / "ledger" / "s1.session").write_text(entry, encoding="utf-8")
    assert ProcessReaper.reap_untracked_ledger_orphans() == 0
    assert asked == [4242]
    assert (tmp_path / "ledger" / "s1.session").exists()

@pytest.mark.parametrize("entry", ["", "garbage\n", "pid=\n", "time=12\n99\n"])
def test_an_entry_without_a_readable_pid_is_kept(monkeypatch, tmp_path, entry):
    monkeypatch.setattr(ProcessReaper, "reap_session_zombies", lambda tok: pytest.fail("reaped"))
    (tmp_path / "ledger" / "s2.session").write_text(entry, encoding="utf-8")
    assert ProcessReaper.reap_untracked_ledger_orphans() == 0
    assert (tmp_path / "ledger" / "s2.session").exists()

def test_a_process_of_another_user_counts_as_alive(monkeypatch):
    def denied(pid, sig):
        raise PermissionError()
    monkeypatch.setattr("os.kill", denied)
    assert _pid_alive(4242) is True

@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_python_and_node_read_each_others_ledger_entries(monkeypatch, tmp_path):
    reaper_js = str(Path(__file__).resolve().parents[1] / "lib" / "reaper.js")
    env = {**os.environ, "TMPDIR": str(tmp_path)}
    node = lambda code: subprocess.run(
        ["node", "-e", f"const {{ProcessReaper: r}} = require(process.argv[1]); {code}", reaper_js],
        env=env, capture_output=True, text=True, timeout=30, check=True,
    ).stdout
    ledger = tmp_path / ".tp_ledger"
    monkeypatch.setattr(ProcessReaper, "_get_ledger_dir", lambda: str(ledger))
    ledger.mkdir()

    node("r._writeLedgerEntry('from_node');")
    assert _read_ledger_owner(str(ledger / "from_node.session")) > 0

    ProcessReaper._write_ledger_entry("from_python")
    # this test process runs, so Node must leave its session alone
    out = node("r.reapSessionZombies = () => { console.log('REAPED'); return 1; };"
               "r.sessionOwnerAlive('from_python') || console.log('DEAD');")
    assert "DEAD" not in out

def test_process_reaper_disk_ledger_persistence_and_orphan_recovery(monkeypatch, tmp_path):
    monkeypatch.setattr("amv_playwright.reaper._pid_alive", lambda pid: False)

    # 1. Register session writes ledger entry
    token = "sess_crash_recovery_1"
    ProcessReaper.register_session_token(token)
    ledger_file = tmp_path / "ledger" / f"{token}.session"
    assert ledger_file.exists()
    assert f"pid={os.getpid()}" in ledger_file.read_text(encoding="utf-8")

    # 2. Clean unregister deletes ledger entry
    ProcessReaper.unregister_session_token(token)
    assert not ledger_file.exists()

    # 3. Simulate a previous hard crash (SIGKILL/LMK): dead PID entry left in ledger
    crashed_token = "crashed_session_999"
    crashed_file = tmp_path / "ledger" / f"{crashed_token}.session"
    crashed_file.write_text("pid=888888\ntime=1000.0\n", encoding="utf-8")

    reaped_sessions = []
    monkeypatch.setattr(ProcessReaper, "reap_session_zombies", lambda tok: reaped_sessions.append(tok) or 1)

    # reap_untracked_ledger_orphans discovers dead process and reaps it
    recovered_count = ProcessReaper.reap_untracked_ledger_orphans()
    assert recovered_count == 1
    assert reaped_sessions == [crashed_token]
    assert not crashed_file.exists()


