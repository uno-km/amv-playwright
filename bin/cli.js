#!/usr/bin/env node
/**
 * Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
 * SPDX-License-Identifier: Apache-2.0 OR Commercial-License
 */

/**
 * AMV-Playwright Command Line Interface (CLI) for Node.js
 * @license MIT
 */

'use strict';

const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');
const {
    isTermux,
    getCpuArchitecture,
    getAndroidSdkVersion,
    findChromiumBinary,
    findNodeBinary,
    getInstalledChromiumVersion
} = require('../lib/platform');
const { ProcessReaper } = require('../lib/reaper');

function printBanner() {
    console.log('====================================================');
    console.log(' AMV-Playwright Doctor & Diagnostic Suite (Node.js)');
    console.log('====================================================');
}

function runDoctor() {
    let healthy = true;
    printBanner();
    const termux = isTermux();
    console.log(`[1/6] Operating Environment: ${termux ? 'Android Termux (Native Bionic)' : 'Standard Desktop OS'}`);

    try {
        const arch = getCpuArchitecture();
        console.log(`[2/6] CPU Architecture:      ${arch} (Supported)`);
    } catch (e) {
        healthy = false;
        console.log(`[2/6] CPU Architecture:      ERROR (${e.message})`);
    }

    if (termux) {
        const sdk = getAndroidSdkVersion();
        console.log(`[3/6] Android SDK Version:   API Level ${sdk} (Android ${sdk >= 34 ? '14+' : sdk >= 31 ? '12/13' : '10/11'})`);
    } else {
        console.log(`[3/6] Android SDK Version:   N/A (Desktop)`);
    }

    try {
        const nodePath = findNodeBinary();
        const nodeVer = process.version;
        console.log(`[4/6] Node.js Executable:    ${nodePath} (${nodeVer})`);
    } catch (e) {
        healthy = false;
        console.log(`[4/6] Node.js Executable:    NOT FOUND (${e.message})`);
    }

    try {
        const chromePath = findChromiumBinary();
        const chromeVer = getInstalledChromiumVersion();
        console.log(`[5/6] Chromium Executable:   ${chromePath} (Version: ${chromeVer})`);
    } catch (e) {
        healthy = false;
        console.log(`[5/6] Chromium Executable:   NOT FOUND (${e.message})`);
    }

    // Process Ledger Check
    const reaped = ProcessReaper.reapUntrackedLedgerOrphans();
    console.log(`[6/6] Process Session Ledger: Cleaned ${reaped} orphaned crash sessions.`);

    console.log('----------------------------------------------------');
    console.log(healthy ? 'Diagnostic result: Everything is healthy and ready!' : 'Diagnostic result: UNHEALTHY, see above.');
    if (!healthy) process.exitCode = 1;
    console.log('====================================================\n');
}

function runInstall() {
    console.log('====================================================');
    console.log(' AMV-Playwright Auto-Installer & Provisioner');
    console.log('====================================================');
    if (isTermux()) {
        console.log('[1/2] Automatically provisioning chromium & system tools via pkg...');
        try {
            execSync('pkg update -y && pkg install -y x11-repo && pkg update -y && pkg install -y chromium nodejs-lts termux-api procps', { stdio: 'inherit' });
        } catch (e) {
            console.warn(`[AMV-Playwright] pkg update/install failed (exit code ${e.status}), see its output above.`);
            process.exitCode = 1;
        }
    } else {
        console.log('[1/2] Non-Termux desktop OS detected. Skipping pkg install.');
    }
    console.log('\n[2/2] Running full system health verification:');
    runDoctor();
}

function runReap() {
    console.log('[AMV-Playwright] Scanning for orphaned session processes and dead ledgers...');
    const count = ProcessReaper.reapUntrackedLedgerOrphans();
    console.log(`[AMV-Playwright] Done. Reaped ${count} orphan processes.`);
}

function runHelp() {
    console.log(`
Usage: amv-playwright <command> [options]

Commands:
  crawl <url>   Navigate to URL, scrape target elements, with optional tunnel bypass
                Options:
                  --bypass-tunnel, --tunnel-bypass   Bypass VPN/dnsproxyd via direct UDP socket DNS
                  --dns <server>                     Public DNS server IPv4 (default: 8.8.8.8)
                  -s, --selector <sel>               CSS selector to extract text/input value
                  --timeout <ms>                     Navigation timeout in ms (default: 30000)
  install       Auto-provision Chromium & system dependencies and run diagnostics
  doctor        Run 6-tier system diagnostics and health report
  reap          Scan and terminate orphaned Chromium zombie processes
  help          Show this help message

Examples:
  npx amv-playwright crawl https://example.com --bypass-tunnel
  npx amv-playwright crawl https://ameva.pro/lib/diffusion/create --bypass-tunnel -s "#promptInput"
  npx amv-playwright doctor
  npx amv-playwright reap
`);
}

/** @returns {object} options of `crawl`; throws on an unknown option or a missing value */
function parseCrawlArgs(crawlArgs) {
    const parsed = { url: null, bypassTunnel: false, dnsServer: '8.8.8.8', selector: null, timeout: 30000 };
    const valueOptions = { '--dns': 'dnsServer', '--dns-server': 'dnsServer', '-s': 'selector', '--selector': 'selector', '--timeout': 'timeout' };
    for (let i = 0; i < crawlArgs.length; i++) {
        const arg = crawlArgs[i];
        if (arg === '--bypass-tunnel' || arg === '--tunnel-bypass') {
            parsed.bypassTunnel = true;
        } else if (Object.hasOwn(valueOptions, arg)) {
            const value = crawlArgs[++i];
            if (value === undefined) throw new Error(`${arg} needs a value`);
            parsed[valueOptions[arg]] = value;
        } else if (!arg.startsWith('-') && !parsed.url) {
            parsed.url = arg;
        } else {
            throw new Error(`unknown argument: ${arg}`);
        }
    }
    if (!parsed.url) throw new Error('crawl requires a URL, e.g. amv-playwright crawl https://example.com');
    if (!/^\d+$/.test(String(parsed.timeout))) throw new Error(`--timeout must be a number of milliseconds, got ${parsed.timeout}`);
    parsed.timeout = Number(parsed.timeout);
    return parsed;
}

async function runCrawl(crawlArgs) {
    let parsed;
    try {
        parsed = parseCrawlArgs(crawlArgs);
    } catch (e) {
        console.error(`[-] ${e.message}`);
        process.exit(1);
    }
    const { url, bypassTunnel, dnsServer, selector, timeout } = parsed;
    // Before launch(), so that this runs first; process.exit() then ends the browser.
    process.on('SIGINT', () => {
        console.error('[-] Interrupted.');
        process.exit(130);
    });

    console.log(`[*] amv-playwright crawl (Node.js): ${url}`);
    if (bypassTunnel) {
        console.log(`[*] Bypass-Tunnel: ACTIVE (DNS: ${dnsServer})`);
    } else {
        console.log('[*] Bypass-Tunnel: INACTIVE (using standard system routing)');
    }

    const { launch } = require('../lib/browser');
    let browser = null;
    try {
        browser = await launch(null, {
            headless: true,
            bypassTunnel,
            dnsServer
        });
        const page = await browser.newPage();
        const resp = await page.goto(url, { timeout, waitUntil: 'domcontentloaded' });
        console.log(`[+] Navigation completed. HTTP Status: ${resp ? resp.status() : 'unknown'}`);

        if (selector) {
            const el = await page.waitForSelector(selector, { timeout: Math.min(timeout, 10000) }).catch((e) => {
                throw new Error(`selector '${selector}' was not found: ${e.message.split('\n')[0]}`);
            });
            if (el) {
                const val = await el.inputValue().catch(() => null);
                const txt = await el.textContent().catch(() => null);
                console.log(`[+] Extracted (${selector}):\n${val || txt || ''}`);
            } else {
                console.log(`[-] Selector '${selector}' not found.`);
            }
        } else {
            const title = await page.title();
            console.log(`[+] Page Title: ${title}`);
        }
    } catch (err) {
        console.error(`[-] Crawl failed: ${String(err.message).split('\n')[0]}`);
        process.exitCode = 1;
    } finally {
        if (browser) await browser.close();
    }
}

const args = process.argv.slice(2);
// `amv-playwright-install`, `-doctor` and `-reap` are this file under another name
const invoked = path.basename(process.argv[1] || '').replace(/\.(c?js|cmd)$/, '').replace('amv-playwright-', '');
const command = args[0] || (['install', 'doctor', 'reap'].includes(invoked) ? invoked : 'doctor');

// --help must not start the command it asks about
switch (args.includes('--help') || args.includes('-h') ? 'help' : command) {
    case 'crawl':
    case '--crawl':
        runCrawl(args.slice(1));
        break;
    case 'install':
    case '--install':
    case '-i':
        runInstall();
        break;
    case 'doctor':
    case '--doctor':
    case '-d':
        runDoctor();
        break;
    case 'reap':
    case '--reap':
    case '-r':
        runReap();
        break;
    case 'help':
    case '--help':
    case '-h':
        runHelp();
        break;
    default:
        console.log(`Unknown command: ${command}`);
        runHelp();
        process.exit(1);
}
