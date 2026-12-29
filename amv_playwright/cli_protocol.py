# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""
amv_playwright.cli_protocol
AMEVA Component Protocol v1 — Playwright CLI 엔트리포인트

사용:
    amv-playwright component info --json
    amv-playwright component doctor-lite --json
    amv-playwright instance list --json
    amv-playwright instance start --json
    amv-playwright instance stop INSTANCE_ID --json
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None):
    """`amv-playwright`: component/instance go to the AMEVA protocol, everything else to the main CLI."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] not in ("component", "model", "instance"):
        from amv_playwright.__main__ import main as cli_main
        sys.exit(cli_main(argv))

    parser = argparse.ArgumentParser(
        prog="amv-playwright",
        description="amv-playwright [AMEVA Protocol v1] component/instance CLI"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # ── AMEVA Component Protocol v1 ─────────────────────────────────────────
    try:
        from ameva_component.cli_support import build_protocol_subcommands, dispatch_protocol
    except ImportError:
        print("[ERROR] amv-component-sdk not installed.", file=sys.stderr)
        sys.exit(1)
    build_protocol_subcommands(subparsers)
    args = parser.parse_args(argv)
    from amv_playwright.control import PlaywrightControl
    dispatch_protocol(args, PlaywrightControl())


if __name__ == "__main__":
    main()
