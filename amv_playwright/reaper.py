# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Process lifecycle, targeted session zombie reaper, and Android WakeLock manager.

Ensures deterministic destruction of Chromium child processes without collateral damage
to unrelated user processes, protects against multi-threading race conditions,
and preserves OS signal handlers (SIG_IGN / SIG_DFL) cleanly.
"""

import atexit
import asyncio
import os
import time
import signal
import subprocess
import shutil
import sys
import glob
import tempfile
import threading
import logging
import warnings
from typing import Set, Optional, Callable, Dict, Any, List, Tuple
from .cli_runner import SIGINT_RECEIVED, run_command
from .exceptions import ProcessLifecycleError

logger = logging.getLogger(__name__)

SIGKILL_SIGNAL = getattr(signal, "SIGKILL", 9)
SIGTERM_SIGNAL = getattr(signal, "SIGTERM", 15)
WNOHANG_FLAG = getattr(os, "WNOHANG", 1)

SESSION_FLAG_PREFIX = "--termux-session-id="
CHROMIUM_EXECUTABLE_NAMES = frozenset({
    "chrome", "chromium", "chromium-browser", "google-chrome", "headless_shell",
    "chrome-headless-shell", "msedge", "chrome.exe", "msedge.exe",
})


def _is_session_process(argv: List[str], session_token: Optional[str] = None) -> bool:
    """True for a Chromium executable that carries the session flag as one of its arguments.

    A command line that only contains the text (grep, an editor, a shell) is not one.
    Without a token, any session of this package matches.
    """
    # Chromium children rewrite their command line into one space separated string.
    if len(argv) == 1:
        argv = argv[0].split()
    # Google Play Termux starts programs through the system linker.
    if len(argv) > 1 and os.path.basename(argv[0]) in ("linker", "linker64"):
        argv = argv[1:]
    if not argv or os.path.basename(argv[0]) not in CHROMIUM_EXECUTABLE_NAMES:
        return False
    if session_token is None:
        return any(a.startswith(SESSION_FLAG_PREFIX) for a in argv[1:])
    return SESSION_FLAG_PREFIX + session_token in argv[1:]


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True  # the process exists but belongs to another user
    except OSError:
        return False
    return True


def _read_ledger_owner(path: str) -> Optional[int]:
    """Owner PID of a ledger entry, from a "pid=N" line (Python) or a bare first line (Node).

    Returns None when no PID can be read.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.read(4096).splitlines()]
    except (OSError, UnicodeDecodeError) as read_err:
        logger.warning("Failed reading session file %s: %s", path, read_err)
        return None
    for index, line in enumerate(lines):
        if line.startswith("pid="):
            line = line[4:].strip()
        elif index:
            continue
        if line.isdigit() and int(line) > 0:
            return int(line)
    return None

# True non-blocking waitpid with WNOHANG is strictly POSIX (Linux/Termux/macOS).
# On Windows, os.waitpid calls MSVCRT _cwait which blocks synchronously and causes hangs.
HAS_POSIX_WAITPID: bool = (
    hasattr(os, "waitpid")
    and hasattr(os, "WNOHANG")
    and sys.platform != "win32"
)

def _terminate_pid_gracefully(pid: int, graceful_timeout: float = 0.05) -> bool:
    """Attempt graceful SIGTERM first, waiting briefly for resource release, then SIGKILL if needed.
    
    Handles both direct children (reaped via waitpid on POSIX) and grandchild processes (Chromium spawned by Node.js driver)
    using bounded non-blocking kill polling to prevent event-loop freezing.
    """
    try:
        os.kill(pid, SIGTERM_SIGNAL)
    except (ProcessLookupError, PermissionError):
        return True

    # 1. Immediate non-blocking waitpid check for direct child processes (POSIX only)
    if HAS_POSIX_WAITPID:
        try:
            w_pid, _ = os.waitpid(pid, WNOHANG_FLAG)
            if w_pid == pid:
                return True
        except (ChildProcessError, OSError) as e:
            # Normal POSIX behavior for grandchild processes (Chromium spawned by Node)
            logger.debug("waitpid on PID %d (grandchild): %s", pid, e)

    # 2. Bounded brief polling for process exit (max 0.05s)
    deadline = time.time() + graceful_timeout
    while time.time() < deadline:
        if HAS_POSIX_WAITPID:
            try:
                w_pid, _ = os.waitpid(pid, WNOHANG_FLAG)
                if w_pid == pid:
                    return True
            except (ChildProcessError, OSError) as e:
                logger.debug("waitpid polling on PID %d: %s", pid, e)
        try:
            os.kill(pid, 0)
            time.sleep(0.01)
        except (ProcessLookupError, PermissionError):
            return True

    # 3. Forceful termination if process lingers
    try:
        os.kill(pid, SIGKILL_SIGNAL)
    except (ProcessLookupError, PermissionError):
        return True

    # 4. Final non-blocking reap for direct child (POSIX only)
    if HAS_POSIX_WAITPID:
        try:
            os.waitpid(pid, WNOHANG_FLAG)
        except (ChildProcessError, OSError) as e:
            logger.debug("final waitpid on PID %d: %s", pid, e)

    return True

class ProcessReaper:
    """Thread-safe unified process manager for Termux Playwright.
    
    Architecture (Two-Tier Tracking Model):
    ---------------------------------------
    1. Primary (Automatic Session Reaper):
       Playwright spawns Chromium via Node.js RPC bridge, meaning the Python driver
       cannot know Chromium's OS PID at launch time. We inject a compact 8-char session
       tag (--termux-session-id={uuid}) into Chromium's argv and track it in `_tracked_sessions`.
       When closing or handling signals, we discover and terminate only processes tagged with this token.
    2. Auxiliary (Direct PID Registry):
       If a user or worker process explicitly registers child PIDs (e.g. background sidecars,
       helper daemons), they are tracked in `_tracked_pids`.
       
    Concurrency & Isolation:
    - Thread-safe state managed by `threading.RLock()`.
    - Snapshot-and-clear pattern prevents deadlocks and eliminates memory leaks.
    - Zero collateral damage to other Termux sessions or unrelated system processes.
    """

    _lock: threading.RLock = threading.RLock()
    _cleanup_lock: threading.Lock = threading.Lock()
    _tracked_pids: Set[int] = set()
    _tracked_sessions: Set[str] = set()
    _installed_handlers: bool = False
    _original_signal_handlers: Dict[int, Any] = {}

    @classmethod
    def register_pid(cls, pid: int) -> None:
        """Register an explicit child process PID for lifecycle tracking in a thread-safe manner."""
        with cls._lock:
            cls._install_hooks_if_needed()
            current_pid = os.getpid()
            if pid > 0 and pid != current_pid:
                cls._tracked_pids.add(pid)

    @classmethod
    def unregister_pid(cls, pid: int) -> None:
        """Remove a cleanly exited child PID from tracking."""
        with cls._lock:
            cls._tracked_pids.discard(pid)

    @classmethod
    def _get_ledger_dir(cls) -> str:
        """Return the directory used for persistent session ledger files."""
        tmp_dir = os.environ.get("TMPDIR") or tempfile.gettempdir()
        ledger_dir = os.path.join(tmp_dir, ".tp_ledger")
        try:
            os.makedirs(ledger_dir, exist_ok=True)
        except OSError as mk_err:
            logger.debug("Failed creating ledger_dir %s: %s", ledger_dir, mk_err)
        return ledger_dir

    @classmethod
    def _write_ledger_entry(cls, session_token: str) -> None:
        """Persist active session token and process PID to disk ledger for post-crash recovery."""
        try:
            ledger_dir = cls._get_ledger_dir()
            os.makedirs(ledger_dir, exist_ok=True)
            entry_path = os.path.join(ledger_dir, f"{session_token}.session")
            with open(entry_path, "w", encoding="utf-8") as f:
                # Bare first line for the Node reader, "pid=" line for the Python one (also in earlier releases).
                f.write(f"{os.getpid()}\npid={os.getpid()}\ntime={time.time()}\n")
        except OSError as e:
            logger.warning("Failed writing ledger entry for session '%s': %s", session_token, e)

    @classmethod
    def _remove_ledger_entry(cls, session_token: str) -> None:
        """Remove persisted session token from disk ledger upon clean exit."""
        try:
            ledger_dir = cls._get_ledger_dir()
            entry_path = os.path.join(ledger_dir, f"{session_token}.session")
            if os.path.exists(entry_path):
                os.remove(entry_path)
        except Exception as e:
            logger.debug("Failed removing ledger entry for session '%s': %s", session_token, e)

    @classmethod
    def _dead_sessions(cls) -> List[Tuple[str, str]]:
        """Ledger entries (token, path) whose owning process is known to be gone."""
        dead: List[Tuple[str, str]] = []
        ledger_dir = cls._get_ledger_dir()
        if not os.path.isdir(ledger_dir):
            return dead
        try:
            with os.scandir(ledger_dir) as entries:
                for entry in entries:
                    if not (entry.is_file() and entry.name.endswith(".session")):
                        continue
                    token = entry.name[:-len(".session")]
                    with cls._lock:
                        if token in cls._tracked_sessions:
                            continue
                    owner = _read_ledger_owner(entry.path)
                    # An untracked entry with our own PID is from an earlier process that had this PID.
                    if owner is None or (owner != os.getpid() and _pid_alive(owner)):
                        continue
                    dead.append((token, entry.path))
        except OSError as e:
            logger.warning("Failed scanning ledger orphans in '%s': %s", ledger_dir, e)
        return dead

    @classmethod
    def _drop_dead_entry(cls, token: str, path: str) -> None:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as rm_err:
            logger.warning("Failed removing stale session file %s: %s", path, rm_err)

    @classmethod
    def session_owner_alive(cls, session_token: str) -> bool:
        """True while the ledger names a running owner, or cannot be read."""
        path = os.path.join(cls._get_ledger_dir(), f"{session_token}.session")
        if not os.path.exists(path):
            return False
        owner = _read_ledger_owner(path)
        return owner is None or _pid_alive(owner)

    @classmethod
    def reap_untracked_ledger_orphans(cls) -> int:
        """Reap the Chromium processes of sessions whose owner process is gone.

        Covers owners killed by SIGKILL / Android LMK before their cleanup ran. Sessions of
        running programs, and entries without a readable PID, are left alone.

        Returns:
            int: Number of orphaned sessions recovered and reaped.
        """
        reaped_count = 0
        for token, path in cls._dead_sessions():
            cls.reap_session_zombies(token)
            cls._drop_dead_entry(token, path)
            reaped_count += 1
            logger.info("Auto-recovered and reaped dead session '%s' from previous crash.", token)
        return reaped_count

    @classmethod
    def register_session_token(cls, session_token: str) -> None:
        """Register a unique session token for targeted process discovery and disk ledger persistence."""
        if not session_token:
            return
        with cls._lock:
            cls._install_hooks_if_needed()
            cls._tracked_sessions.add(session_token)
            cls._write_ledger_entry(session_token)

    @classmethod
    def unregister_session_token(cls, session_token: str) -> None:
        """Remove session token from memory and persistent disk ledger when session closes cleanly."""
        with cls._lock:
            cls._tracked_sessions.discard(session_token)
            cls._remove_ledger_entry(session_token)

    @classmethod
    def kill_all_tracked(cls) -> None:
        """Forcefully terminate only registered child processes and session-tagged processes.
        
        Design: Serializes cleanup under _cleanup_lock so concurrent callers block until cleanup
        is complete rather than exiting prematurely. Snapshots tracked state under _lock,
        then performs termination outside _lock to prevent deadlock.
        """
        with cls._cleanup_lock:
            with cls._lock:
                pids_snapshot = set(cls._tracked_pids)
                sessions_snapshot = set(cls._tracked_sessions)
                cls._tracked_pids.clear()
                cls._tracked_sessions.clear()

            if not pids_snapshot and not sessions_snapshot:
                return

            current_pid = os.getpid()
            # 1. Terminate directly tracked PIDs — no lock held, never kill self
            for pid in pids_snapshot:
                if pid != current_pid and pid > 0:
                    _terminate_pid_gracefully(pid)

            # 2. Reap session-scoped orphaned processes — no lock held
            for token in sessions_snapshot:
                try:
                    cls.reap_session_zombies(token)
                except Exception as exc:
                    logger.warning("Session zombie cleanup failed for token '%s': %s", token, exc)

    @classmethod
    def discover_session_pids(cls, session_token: str) -> Set[int]:
        """PIDs of the Chromium processes started with this session token.

        Reads /proc/[pid]/cmdline, and asks ps only where /proc shows nothing.
        """
        if not session_token:
            return set()
        found = cls._scan_proc_for_sessions({session_token})
        if not found:
            found = cls._discover_via_ps(session_token)
        return found

    @staticmethod
    def _discover_via_ps(session_token: str) -> Set[int]:
        """The same match on `ps -o pid,args`, for systems that hide /proc."""
        found_pids: Set[int] = set()
        if sys.platform == "win32" or not shutil.which("ps"):
            return found_pids
        wide_env = {**os.environ, "COLUMNS": "4096"}
        for ps_cmd in (["ps", "-A", "-ww", "-o", "pid,args"], ["ps", "-A", "-o", "pid,args"]):
            try:
                res = subprocess.run(
                    ps_cmd, capture_output=True, text=True, timeout=1.0, check=False, env=wide_env
                )
            except (subprocess.TimeoutExpired, OSError) as e:
                logger.debug("ps fallback '%s' failed: %s", " ".join(ps_cmd), e)
                continue
            if res.returncode != 0:
                continue
            for line in res.stdout.splitlines():
                parts = line.split()
                if len(parts) > 1 and parts[0].isdigit() and _is_session_process(parts[1:], session_token):
                    pid = int(parts[0])
                    if pid != os.getpid():
                        found_pids.add(pid)
            break
        return found_pids

    @classmethod
    def reap_session_zombies(cls, session_token: str) -> int:
        """Targeted synchronous cleanup: Kills ONLY Chromium instances tagged with this exact session token.
        
        Zero collateral damage to other user browser sessions or background tasks.
        """
        target_pids = cls.discover_session_pids(session_token)
        reaped_count = 0
        current_pid = os.getpid()

        for pid in target_pids:
            if pid == current_pid:
                continue  # Never kill self
            if _terminate_pid_gracefully(pid):
                reaped_count += 1

        return reaped_count

    @classmethod
    async def reap_session_zombies_async(cls, session_token: str) -> int:
        """Non-blocking asynchronous version of reap_session_zombies offloaded to worker thread."""
        return await asyncio.get_running_loop().run_in_executor(None, cls.reap_session_zombies, session_token)

    @classmethod
    async def kill_all_tracked_async(cls) -> None:
        """Non-blocking asynchronous version of kill_all_tracked offloaded to worker thread."""
        await asyncio.get_running_loop().run_in_executor(None, cls.kill_all_tracked)

    @staticmethod
    def _scan_proc_for_sessions(session_tokens: Set[str]) -> Set[int]:
        """PIDs of this user's Chromium processes that belong to one of the sessions. Starts no subprocess."""
        found: Set[int] = set()
        current_pid = os.getpid()
        current_uid = os.getuid() if hasattr(os, "getuid") else None
        needles = [(SESSION_FLAG_PREFIX + t).encode("utf-8") for t in session_tokens]
        for cmdline_file in glob.glob("/proc/[0-9]*/cmdline"):
            process_dir = os.path.dirname(cmdline_file)
            name = os.path.basename(process_dir)
            if not name.isdigit() or int(name) == current_pid:
                continue
            try:
                if current_uid is not None and os.stat(process_dir).st_uid != current_uid:
                    continue
                with open(cmdline_file, "rb") as f:
                    # Playwright puts its own long list of switches before ours.
                    data = f.read(65536)
            except OSError:
                continue  # the process ended, or is not ours to read
            if not any(needle in data for needle in needles):
                continue
            argv = [a.decode("utf-8", "replace") for a in data.split(b"\0") if a]
            if any(_is_session_process(argv, t) for t in session_tokens):
                found.add(int(name))
        return found

    @classmethod
    def _signal_safe_kill_all(cls) -> None:
        """Signal-safe emergency reaper for SIGINT/SIGTERM (Async-Signal-Safe).
        
        CRITICAL ARCHITECTURE: Must NEVER execute subprocess.run() or allocate pipes/locks that
        could deadlock when interrupted during an active fork/exec or memory allocation.
        Executes ONLY pure in-memory os.kill() C syscalls and O(1) single-pass /proc iterator.
        """
        # 1. Zero-overhead direct memory hit: os.kill(pid, SIGKILL_SIGNAL)
        current_pid = os.getpid()
        pids_to_kill = tuple(cls._tracked_pids)
        for pid in pids_to_kill:
            if pid != current_pid and pid > 0:
                try:
                    os.kill(pid, SIGKILL_SIGNAL)
                except (ProcessLookupError, PermissionError, OSError) as kill_err:
                    logger.debug("Emergency kill failed for pid %s: %s", pid, kill_err)

        # 2. O(1) Short-circuit if no active sessions
        sessions = {t for t in cls._tracked_sessions if t}
        if not sessions:
            return

        # 3. Single pass over /proc
        for target_pid in cls._scan_proc_for_sessions(sessions):
            try:
                os.kill(target_pid, SIGKILL_SIGNAL)
            except OSError as kill_err:
                logger.debug("Session target kill failed for pid %s: %s", target_pid, kill_err)

    @classmethod
    def _install_hooks_if_needed(cls) -> None:
        """Install atexit and chained signal handlers without hijacking parent frameworks."""
        with cls._lock:
            if cls._installed_handlers:
                return

            atexit.register(cls.kill_all_tracked)

            def _chained_signal_handler(signum, frame):
                prev_handler = cls._original_signal_handlers.get(signum)
                if signum == signal.SIGINT and prev_handler != signal.SIG_IGN:
                    SIGINT_RECEIVED.set()
                cls._signal_safe_kill_all()
                
                # Critical: If parent ignored the signal, preserve SIG_IGN and do NOT exit!
                if prev_handler == signal.SIG_IGN:
                    return
                elif callable(prev_handler):
                    prev_handler(signum, frame)
                elif prev_handler == signal.SIG_DFL:
                    signal.signal(signum, signal.SIG_DFL)
                    os.kill(os.getpid(), signum)
                else:
                    sys.exit(128 + signum)

            for sig in [signal.SIGINT, signal.SIGTERM]:
                try:
                    cls._original_signal_handlers[sig] = signal.getsignal(sig)
                    signal.signal(sig, _chained_signal_handler)
                except (ValueError, AttributeError):
                    warnings.warn(
                        f"Cannot install signal handler for {sig.name} "
                        f"(likely called from a non-main thread). "
                        f"Orphaned Chromium processes may not be cleaned up on {sig.name}. "
                        f"atexit cleanup is still registered.",
                        RuntimeWarning,
                        stacklevel=3,
                    )

            cls._installed_handlers = True


def cli_reap_orphans() -> None:
    """Terminate the Chromium processes left by amv-playwright sessions whose program is gone.

    Sessions of programs that are still running are not touched.
    """
    found = reaped = 0
    for token, path in ProcessReaper._dead_sessions():
        for pid in ProcessReaper.discover_session_pids(token):
            found += 1
            if _terminate_pid_gracefully(pid):
                reaped += 1
                print(f"[+] Terminated orphaned process: PID {pid}")
        ProcessReaper._drop_dead_entry(token, path)

    if not found:
        print("[*] No orphaned amv-playwright Chromium processes found.")
        return
    print(f"\n[*] Reap complete: {reaped}/{found} processes terminated.")


def reap_command(argv: Optional[List[str]] = None) -> int:
    """Console script `amv-playwright-reap`."""
    return run_command(
        "amv-playwright-reap",
        "End the Chromium processes left by amv-playwright sessions whose program is gone.",
        argv,
        lambda args: cli_reap_orphans(),
    )


class TermuxWakeLock:
    """Context manager for acquiring and releasing Termux CPU WakeLock.
    
    Prevents Android Doze mode and CPU deep-sleep from suspending active crawlers.
    Strict by default: Raises ProcessLifecycleError if Termux API tools are missing.
    """

    def __init__(self, fail_silently: bool = False, enabled: bool = True):
        self._acquired = False
        self._fail_silently = fail_silently
        self.enabled = enabled
        self._lock_bin = shutil.which("termux-wake-lock")
        self._unlock_bin = shutil.which("termux-wake-unlock")

    def __enter__(self) -> "TermuxWakeLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()

    def acquire(self) -> bool:
        """Acquire CPU WakeLock via Termux API."""
        if not self.enabled:
            return False
        if not self._lock_bin:
            if not self._fail_silently:
                raise ProcessLifecycleError(
                    "termux-wake-lock binary not found in PATH. "
                    "Inside Termux, install it via: 'pkg install termux-api'. "
                    "Also ensure the companion 'Termux:API' Android app is installed from F-Droid. "
                    "Or pass 'fail_silently=True' if WakeLock is not strictly required."
                )
            return False
            
        try:
            res = subprocess.run([self._lock_bin], check=True, capture_output=True, timeout=3)
            self._acquired = (res.returncode == 0)
            if self._acquired:
                atexit.register(self.release)
            return self._acquired
        except subprocess.TimeoutExpired as e:
            if not self._fail_silently:
                raise ProcessLifecycleError(
                    "Timeout (3s) acquiring WakeLock. The Termux:API companion APK may not be installed on Android. "
                    "Install 'Termux:API' from F-Droid or pass fail_silently=True."
                ) from e
            return False
        except Exception as e:
            if not self._fail_silently:
                raise ProcessLifecycleError(
                    f"Failed to acquire WakeLock ({e}). Ensure Termux:API APK is installed from F-Droid."
                ) from e
            return False

    def release(self) -> bool:
        """Release CPU WakeLock."""
        if not self._acquired:
            return False
            
        try:
            atexit.unregister(self.release)
        except Exception as unreg_err:
            logger.debug("atexit.unregister skipped: %s", unreg_err)

        if not self._unlock_bin:
            if not self._fail_silently:
                raise ProcessLifecycleError("termux-wake-unlock binary not found in PATH")
            return False

        try:
            res = subprocess.run([self._unlock_bin], check=True, capture_output=True, timeout=10)
            self._acquired = False
            return res.returncode == 0
        except Exception as e:
            if not self._fail_silently:
                raise ProcessLifecycleError(f"Failed to release WakeLock: {e}") from e
            return False
