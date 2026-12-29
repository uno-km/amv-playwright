# 📱 AMV-Playwright

> **마이그레이션 안내**: 이 패키지는 `termux-playwright`에서 `amv-playwright`로 이름이 바뀌었습니다. 기존 `termux-playwright` 배포본(PyPI/npm)은 호환을 위해 당분간 유지되나 deprecated 상태이며 더 이상 갱신되지 않습니다. `pip install amv-playwright` / `npm install amv-playwright`로 전환하십시오.
>
> Android **Termux 환경** 또는 **안드로이드 Linux 커널(루팅 없이 Linux 환경이 구동되는 모든 디바이스)** 에서 동작합니다 — Termux 전용이 아닙니다.

[![PyPI version](https://img.shields.io/pypi/v/amv-playwright.svg?color=blue)](https://pypi.org/project/amv-playwright/)
[![npm version](https://img.shields.io/npm/v/amv-playwright.svg?color=red)](https://www.npmjs.com/package/amv-playwright)
[![Total Downloads](https://img.shields.io/pepy/dt/amv-playwright?color=orange)](https://pepy.tech/projects/amv-playwright)
[![Open Collective](https://img.shields.io/badge/Open_Collective-AOSF_Fund-004499?style=flat&logo=opencollective)](https://opencollective.com/ameva-fund)
[![GitHub Sponsors](https://img.shields.io/badge/GitHub_Sponsors-uno--km-ea4aaa?style=flat&logo=githubsponsors)](https://github.com/sponsors/uno-km)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python: 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/)
[![Node: 16+](https://img.shields.io/badge/node-16+-brightgreen.svg)](https://nodejs.org/)
[![Platform](https://img.shields.io/badge/platform-Android%20Termux%20(aarch64%20%7C%20x86__64)-green.svg)](https://termux.dev/)

> Runs Playwright with the Termux Chromium on Android, without PRoot or root, from Python and Node.js.

---

## ⚡ Quick start

### Python

```bash
pkg install python python-greenlet
pip install amv-playwright
amv-playwright-install        # pkg: chromium, nodejs and tools; the Playwright wheel; a platform patch
amv-playwright-doctor
amv-playwright crawl https://example.com
```

The last command prints the HTTP status and the page title:

```
[+] Navigation completed. HTTP Status: 200
[+] Page Title: Example Domain
```

In a virtual environment, create it with `python -m venv --system-site-packages` so that the `python-greenlet` package of Termux is visible.

`amv-playwright-install` patches `coreBundle.js` of the installed Playwright so that it accepts Android; `launch()` applies the patch again after Playwright is upgraded.

## Python

```python
import asyncio
from amv_playwright import async_playwright_termux, launch, block_heavy_resources

async def main():
    async with async_playwright_termux() as p:
        browser = await launch(p, headless=True)
        page = await browser.new_page()
        await block_heavy_resources(page)          # optional: skip images, media and fonts
        await page.goto("https://example.com", timeout=60000, wait_until="domcontentloaded")
        print(await page.title())
        await browser.close()

asyncio.run(main())
```

`launch(p, ...)` takes `low_memory_mode`, `jitless`, `ignore_certificate_errors`, `standalone_mode`, `wake_lock`, `stealth`, `single_process`, `bypass_tunnel`, `dns_server`, and passes other arguments (`headless`, `args`, ...) to Playwright. `launch_sync()` with `sync_playwright_termux()` is the synchronous form.

## Node.js

```bash
npm install amv-playwright playwright-core
npx amv-playwright install        # pkg: chromium, nodejs and tools
```

```javascript
const { launch, blockHeavyResources } = require('amv-playwright');   // `import { launch } from 'amv-playwright'` also works

async function main() {
  const browser = await launch({ headless: true });
  try {
    const page = await browser.newPage();
    await blockHeavyResources(page);
    await page.goto('https://example.com', { timeout: 60000, waitUntil: 'domcontentloaded' });
    console.log(await page.title());
  } finally {
    await browser.close();
  }
}

main();
```

The options are the camelCase forms: `lowMemoryMode`, `jitless`, `standaloneMode`, `wakeLock`, `stealth`, `singleProcess`, `bypassTunnel`, `dnsServer`, `args`.

## Launch options

| Option (Python) | Effect |
| :--- | :--- |
| `jitless` | Runs V8 without JIT. On by default on Android 10+, where the JIT of Termux Chromium is normally blocked. |
| `single_process` | All tabs in one process. On by default on Android 14+, which limits the number of child processes. |
| `low_memory_mode` | 128 MB V8 heap and one renderer. |
| `standalone_mode` | Flags against background throttling. The profile is temporary and removed on close, as with every `launch()`. |
| `wake_lock` | Holds the Termux wake lock while the browser runs and releases it afterwards, also if you had set it yourself: Termux has only one. |
| `stealth` | Adds flags that hide the automation indicator. |
| `bypass_tunnel`, `dns_server` | Resolves names by direct UDP queries to `dns_server` through a local proxy, for when a VPN breaks DNS. |

Chromium is started with `--no-sandbox`, which Termux requires: open only pages you accept that risk for.

```python
import asyncio
from amv_playwright import async_playwright_termux, BrowserBuilder, setup_stealth_context

async def main():
    async with async_playwright_termux() as p:
        browser = await BrowserBuilder().headless(True).bypass_tunnel(True, dns="1.1.1.1").launch(p)
        context = await setup_stealth_context(browser, locale="en-US", enable_canvas_noise=True)
        page = await context.new_page()
        await page.goto("https://example.com")
        print(await page.title())
        await browser.close()

asyncio.run(main())
```

`setup_stealth_context` changes browser properties that sites use for fingerprinting. Whether a given site still detects automation was not tested; respect the terms of the sites you visit. The package also has `HumanMouse`, `HumanKeyboard`, `TurnstileEvaluator` (clicks a Cloudflare Turnstile box; it does not check the outcome) and `CellularIpRotator` (toggles airplane mode, which needs ADB or elevated permission).

## Command line

| Command | Options [default] |
| :--- | :--- |
| `doctor` | - |
| `install` | `--version` [1.48.0] |
| `patch` | - |
| `reap` | - |
| `crawl` | `url`, `-s`, `--selector`, `--bypass-tunnel`, `--tunnel-bypass`, `--dns`, `--dns-server` [8.8.8.8], `--timeout` [30000] |

`amv-playwright-install`, `amv-playwright-doctor`, `amv-playwright-patch` and `amv-playwright-reap` do the same as the subcommands. Commands exit 0 on success, 1 on failure (`doctor`: unhealthy) and 130 on Ctrl+C. `reap` ends only the browsers of sessions whose program is no longer running. With `amv-component-sdk`, `amv-playwright component` and `amv-playwright instance` are available; `instance start` and `drain` answer that they are not supported, because a browser belongs to the program that launches it. The npm command has `crawl`, `install`, `doctor`, `reap` and `help`.

## Long running jobs

```bash
termux-wake-lock          # keep the CPU awake
amv-playwright reap       # end browsers left over by programs that crashed
termux-wake-unlock
```

In Android settings, set the battery use of Termux to unrestricted. On Android 12+ child processes beyond 32 are killed: use `single_process=True`, or raise the limit over ADB (see [the guide](docs/PHANTOM_PROCESS_KILLER_GUIDE.md)).

---

## ⚖️ Disclaimer

> *This project is an independent, community-driven open-source library engineered for the Android Termux ecosystem. It is not directly affiliated with, maintained by, or officially endorsed by the core Termux project or Google LLC.*

---

## 📄 License

This project is licensed under the terms of the [MIT License](LICENSE).



---

## 💖 Sponsorship & Community Backing

AMEVA is an independent open-source public good governed under the **AMEVA Open-Source Foundation (AOSF)**. All sponsorship funds are 100% publicly audited and dedicated to physical ARM64 testbeds and CI/CD GPU runners.

- **Open Collective (Non-Profit 501(c)(6))**: [https://opencollective.com/ameva-fund](https://opencollective.com/ameva-fund)
- **GitHub Sponsors**: [https://github.com/sponsors/uno-km](https://github.com/sponsors/uno-km)
- **Official Foundation Portal**: [https://ameva.pro/docs/foundation/sponsorship.html](https://ameva.pro/docs/foundation/sponsorship.html)
