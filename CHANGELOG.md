# Changelog

All notable changes to amv-playwright will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## v2.0.3 (2027-01-01) — Exact version strings and current package names

### Fixed
- `amv-playwright-install` failed where installing Chromium takes more than five minutes: it ended `pkg` after 300 seconds, `apt` kept running with the lock held, and every retry failed with a message about the mirror. Package installation has no time limit now.
- `amv-playwright-install` checks the sha256 of the downloaded Playwright wheel against the value PyPI states, and installs nothing when it differs or is missing. Before, the download was installed unchecked.
- Closing the browser and the asynchronous cleaning stopped with an `AttributeError` on Python 3.8.
- Python and Node.js no longer take each other's running sessions for dead ones and end their browsers.
- `reap` ends only the browsers of programs that are no longer running, and no other process that merely mentions a session flag.
- `standalone_mode` launches; before, Playwright refused the profile argument every time.
- `--help` of `amv-playwright-install`, `-patch`, `-doctor` and `-reap` shows help instead of running; `install` takes `--version`.
- Installation errors are a report without a traceback, `pkg` output is shown, and no advice says to delete all temporary files.
- A failed or interrupted `crawl` prints one line; `amv-playwright doctor` and the npm `doctor` exit 1 when unhealthy.
- `instance start` and `instance drain` answer "not supported" instead of failing or recording a browser that does not exist.
- Node: Ctrl+C and termination signals no longer end a program that has its own handler for them; the browser is ended, the rest is up to the program.
- Python commands: Ctrl+C ends with "Interrupted." and exit code 130 also while a browser runs; the error of the browser that had just been ended was shown instead.
- `amv-playwright crawl`: Ctrl+C was still reported as "Crawl failed" with exit code 1 on Android, because `asyncio` cancels the task there instead of raising `KeyboardInterrupt`.
- Node: `launch()` no longer swallows unhandled rejections or takes over uncaught exceptions of your program.
- Leaving `async_playwright_termux()` ends only the browsers launched with it, not those of other contexts.
- Node: an argument value that contains `=` is no longer cut, and closed browsers are no longer tracked.
- Node: `crawl` refuses unknown or incomplete options, and `--help` after a command no longer runs it.
- `amv-playwright-doctor` no longer switches the Termux wake lock on and off. That ended a lock that the user had set.
- No program file in the wheel has Windows line endings any more (`amv_playwright/__main__.py` in 2.0.2).
- `__version__` and every other version string now state the version of the package (Python `2.0.0`, Node.js `1.81.0` before). A test compares them.
- Links point to ameva.pro, and the control command names `amv-component-sdk`.
- pip now installs `amv-playwright-install`, `-patch`, `-doctor` and `-reap`; they were listed only in `setup.py` and never installed.
- `amv-playwright` runs `crawl`, `install`, `doctor`, `patch` and `reap` itself; before, it had no `crawl` and `install`/`doctor` only named another command.
- `crawl -s` no longer fails on an element that is not an input.
- Node: `import { launch } from 'amv-playwright'` works, `launch({ ... })` uses its options instead of ignoring them, and the `amv-playwright-install`/`-reap` names run their own command instead of `doctor`.
- README: rewritten to what the code does; unverified benchmark and test-count claims removed.

---

## v2.0.0 (2026-11-04) — Python import name follows the amv-playwright package name

### Changed
- The Python package is now `amv_playwright` (previously `termux_playwright`). Code, CLI entry points, scripts, docs and cross-package references use the amv-* names.
- `import termux_playwright` keeps working through a deprecated alias that returns the same module objects and emits a `DeprecationWarning`. The alias will be removed in a future major release.

### Unchanged
- On-disk cache and data directories (for example `~/.cache/termux-*`) keep their names, so models already downloaded on devices stay in use.
- Termux platform commands (`termux-tts-speak`, `termux-wake-lock`, `termux-api`, ...) keep their names.

---


## [1.81.2] - 2026-09-07

### Changed
- **Documentation & Asset Clean-up**: Purged duplicate HTML documentation files (`blog_post.html`) and synchronized active web navigation endpoints.
- **Security & Report Archival**: Moved legacy historical audit records to isolated AMEVA Foundation research archive.
- **CI/CD Standardization**: Unified release automation pipeline onto zero-redundancy ecosystem release workflow (`release.yml`).

## [1.81.1] - 2026-09-06

### Changed
- **Unified Release Synchronization**: Synchronized dual-engine Python and Node.js package manifests across PyPI and NPM.

## [1.81.0] - 2026-09-06

### Added
- **Direct Socket DNS Bypass Tunnel**: Implemented zero-dependency RFC 1035 UDP socket DNS resolver in both Python (`termux_playwright/tunnel.py`) and Node.js (`lib/tunnel.js`) to completely circumvent Android 14~16 VPN (Tailscale, WireGuard) DNS timeouts.
- **In-Process CONNECT Proxy**: Lightweight loopback HTTP CONNECT proxy (`127.0.0.1:0`) routing Chromium traffic through direct upstream IP sockets with transparent TCP tunneling.
- **Fluent BrowserBuilder API**:
  - Python: `BrowserBuilder().headless(True).bypass_tunnel(True, dns="8.8.8.8").launch()`
  - Node.js: `new BrowserBuilder().headless(true).bypassTunnel(true, '8.8.8.8').launch()`
- **CLI Crawl Command**: `termux-playwright crawl <url> [--bypass-tunnel] [--dns <ip>]` with headless execution, page title, status, and dynamic DOM extraction.
- **Test Coverage**: Added 100% test coverage with 111 passing Python tests and 31 passing Node.js tests.

### Fixed
- **Android VPN DNS Blackhole**: Fixed `page.goto` hanging indefinitely or timing out on Tailscale VPN due to Android `dnsproxyd` / `100.100.100.100` deadlock.

## [1.80.1] - 2026-09-02

### Added
- **Standardized Documentation**: Complete English technical documentation unification and PyPI README integration.
- **Repository Clean-up**: Standardized git remotes and purged -demo legacy remnants.

### Fixed
- **Process Lifecycle**: Hardened ProcessReaper signal handling for Android Linux kernel namespace isolation.
- **Storage Safeguards**: Pre-flight eMMC storage threshold validation prior to browser profile allocations.