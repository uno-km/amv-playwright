#!/usr/bin/env python3
# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
"""Main CLI router for amv-playwright."""

import sys
import argparse
from amv_playwright import __version__
from amv_playwright.cli_runner import INTERRUPTED_EXIT_STATUS, SIGINT_RECEIVED, _follows_interrupt, run_action
from amv_playwright.installer import add_install_arguments, doctor, run_installation_pipeline
from amv_playwright.patcher import cli_patch_core_bundle
from amv_playwright.exceptions import TermuxPlaywrightError
from amv_playwright.reaper import cli_reap_orphans

def cli_crawl(url: str, selector: str = None, bypass_tunnel: bool = False, dns_server: str = "8.8.8.8", timeout: int = 30000):
    """Execute live crawling with optional direct socket DNS bypass-tunnel."""
    import asyncio
    from amv_playwright import async_playwright_termux, launch

    def report(loop, context):
        # After Ctrl+C the pending navigation fails too; that is not news.
        if not SIGINT_RECEIVED.is_set():
            loop.default_exception_handler(context)

    async def _run():
        asyncio.get_running_loop().set_exception_handler(report)
        print(f"[*] amv-playwright crawl: {url}")
        if bypass_tunnel:
            print(f"[*] Bypass-Tunnel: ACTIVE (DNS: {dns_server})")
        else:
            print("[*] Bypass-Tunnel: INACTIVE (using standard system routing)")

        async with async_playwright_termux() as p:
            browser = await launch(
                p,
                headless=True,
                bypass_tunnel=bypass_tunnel,
                dns_server=dns_server,
            )
            try:
                page = await browser.new_page()
                resp = await page.goto(url, timeout=timeout, wait_until="domcontentloaded")
                status = resp.status if resp else "unknown"
                print(f"[+] Navigation completed. HTTP Status: {status}")

                if selector:
                    try:
                        el = await page.wait_for_selector(selector, timeout=min(timeout, 10000))
                    except Exception as err:
                        reason = str(err).splitlines()[0]
                        raise TermuxPlaywrightError(f"selector '{selector}' was not found: {reason}") from err
                    if el:
                        tag = await el.evaluate("e => e.tagName")  # input_value() raises on other elements
                        val = await el.input_value() if tag in ("INPUT", "TEXTAREA", "SELECT") else None
                        txt = await el.text_content()
                        content = val or txt or ""
                        print(f"[+] Extracted ({selector}):\n{content}")
                    else:
                        print(f"[-] Selector '{selector}' not found on page.")
                else:
                    title = await page.title()
                    print(f"[+] Page Title: {title}")
            finally:
                await browser.close()

    asyncio.run(_run())

def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(
        prog="amv-playwright",
        description=f"amv-playwright v{__version__}: Production-grade Playwright and Chromium Web Automation for Android Termux."
    )
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", help="Available subcommands")

    subparsers.add_parser("doctor", help="Inspect Termux environment, Node.js, Chromium, and Bionic patch health")
    install_parser = subparsers.add_parser("install", help="Run 1-Click Termux Playwright automatic installation pipeline")
    add_install_arguments(install_parser)
    subparsers.add_parser("patch", help="Apply or verify Bionic bypass patch to Playwright coreBundle.js")
    subparsers.add_parser("reap", help="Reap and kill lingering orphan/zombie Chromium browser processes")

    crawl_parser = subparsers.add_parser("crawl", help="Navigate to URL, scrape target elements, with optional tunnel bypass")
    crawl_parser.add_argument("url", help="Target URL to navigate to")
    crawl_parser.add_argument("-s", "--selector", default=None, help="CSS selector of element to extract text/value from")
    crawl_parser.add_argument("--bypass-tunnel", "--tunnel-bypass", dest="bypass_tunnel", action="store_true", help="Bypass VPN/dnsproxyd via direct UDP socket DNS query")
    crawl_parser.add_argument("--dns", "--dns-server", dest="dns_server", default="8.8.8.8", help="DNS server IPv4 address when bypass-tunnel is active (default: 8.8.8.8)")
    crawl_parser.add_argument("--timeout", type=int, default=30000, help="Navigation timeout in milliseconds (default: 30000)")

    if len(argv) == 0:
        parser.print_help()
        return 0

    args = parser.parse_args(argv)

    if args.command == "doctor":
        return run_action(lambda: 0 if doctor() else 1)
    if args.command == "install":
        return run_action(lambda: run_installation_pipeline(version=args.version))
    if args.command == "patch":
        return run_action(cli_patch_core_bundle)
    if args.command == "reap":
        return run_action(cli_reap_orphans)
    if args.command == "crawl":
        SIGINT_RECEIVED.clear()
        try:
            cli_crawl(
                url=args.url,
                selector=args.selector,
                bypass_tunnel=args.bypass_tunnel,
                dns_server=args.dns_server,
                timeout=args.timeout,
            )
        except KeyboardInterrupt:
            print("[-] Interrupted.", file=sys.stderr)
            return INTERRUPTED_EXIT_STATUS
        except Exception as err:
            if _follows_interrupt(err):
                print("[-] Interrupted.", file=sys.stderr)
                return INTERRUPTED_EXIT_STATUS
            # Anything a web page or the network can cause: one line, the call log adds nothing here.
            reason = (str(err).strip() or type(err).__name__).splitlines()[0]
            print(f"[-] Crawl failed: {reason}", file=sys.stderr)
            return 1
        return 0

    parser.print_help()
    return 1

if __name__ == "__main__":
    sys.exit(main())
