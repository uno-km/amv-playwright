# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Shared behaviour of the console scripts: arguments first, exit status, errors without traceback."""

import argparse
import subprocess
import sys
from typing import Callable, List, Optional

from .exceptions import TermuxPlaywrightError

INTERRUPTED_EXIT_STATUS = 130


def _follows_interrupt(err: Optional[BaseException]) -> bool:
    """Ctrl+C also ends the browser, and closing it then fails: that error hides the KeyboardInterrupt."""
    while err is not None:
        if isinstance(err, KeyboardInterrupt):
            return True
        err = err.__cause__ or err.__context__
    return False


def run_action(action: Callable[[], Optional[int]]) -> int:
    """Run an action: 0 (or its own status) on success, 1 on an expected error, 130 on Ctrl+C."""
    try:
        status = action()
    except KeyboardInterrupt:
        print("[-] Interrupted.", file=sys.stderr)
        return INTERRUPTED_EXIT_STATUS
    except Exception as err:
        if _follows_interrupt(err):
            print("[-] Interrupted.", file=sys.stderr)
            return INTERRUPTED_EXIT_STATUS
        if not isinstance(err, (TermuxPlaywrightError, OSError, subprocess.SubprocessError)):
            raise
        print(err, file=sys.stderr)
        return 1
    return status or 0


def run_command(
    prog: str,
    description: str,
    argv: Optional[List[str]],
    action: Callable[[argparse.Namespace], Optional[int]],
    configure: Optional[Callable[[argparse.ArgumentParser], None]] = None,
) -> int:
    """Parse the arguments, so that --help never starts the action, then run it."""
    parser = argparse.ArgumentParser(prog=prog, description=description)
    if configure:
        configure(parser)
    args = parser.parse_args(argv)
    return run_action(lambda: action(args))
