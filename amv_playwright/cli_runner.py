# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Shared behaviour of the console scripts: arguments first, exit status, errors without traceback."""

import argparse
import subprocess
import sys
from typing import Callable, List, Optional

from .exceptions import TermuxPlaywrightError

INTERRUPTED_EXIT_STATUS = 130


def run_action(action: Callable[[], Optional[int]]) -> int:
    """Run an action: 0 (or its own status) on success, 1 on an expected error, 130 on Ctrl+C."""
    try:
        status = action()
    except KeyboardInterrupt:
        print("[-] Interrupted.", file=sys.stderr)
        return INTERRUPTED_EXIT_STATUS
    except (TermuxPlaywrightError, OSError, subprocess.SubprocessError) as err:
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
