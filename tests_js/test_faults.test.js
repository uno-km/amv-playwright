// SPDX-License-Identifier: Apache-2.0 OR Commercial-License
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { ProcessReaper } = require('../lib/reaper');

const lib = (name) => JSON.stringify(path.join(__dirname, '..', 'lib', name));
const cli = path.join(__dirname, '..', 'bin', 'cli.js');

// its own temporary folder, so that no ledger of this machine is read
function tempDir(t) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'amvpw-test-'));
    const before = process.env.TMPDIR;
    process.env.TMPDIR = dir;
    t.after(() => {
        if (before === undefined) delete process.env.TMPDIR;
        else process.env.TMPDIR = before;
        fs.rmSync(dir, { recursive: true, force: true });
    });
    return dir;
}

function run(t, preload, args) {
    const dir = tempDir(t);
    const file = path.join(dir, 'preload.js');
    fs.writeFileSync(file, preload);
    return spawnSync(process.execPath, ['-r', file, ...args], {
        encoding: 'utf8', timeout: 30000, env: { ...process.env, TMPDIR: dir }
    });
}

const fakePlaywright = (goto) => `
const Module = require('module');
const load = Module._load;
Module._load = function (request, ...rest) {
    if (request === 'playwright') {
        return { chromium: { launch: async () => ({
            on: () => {}, close: async () => console.log('CLOSED'),
            newPage: async () => ({ goto: async () => { ${goto} } })
        }) } };
    }
    return load.call(this, request, ...rest);
};`;

test('a session of a running program is kept, whichever language wrote the entry', (t) => {
    const dir = path.join(tempDir(t), '.tp_ledger');
    fs.mkdirSync(dir);
    const pid = process.ppid;
    const entries = {
        python: `pid=${pid}\ntime=1.5\n`, node: `${pid}\n1790000000000\n`,
        both: `${pid}\npid=${pid}\ntime=1.5\n`, unreadable: 'garbage\n', empty: ''
    };
    for (const [name, text] of Object.entries(entries)) fs.writeFileSync(path.join(dir, `${name}.session`), text);
    fs.writeFileSync(path.join(dir, 'dead.session'), 'pid=9999999\n');

    const reaped = [];
    t.mock.method(ProcessReaper, 'reapSessionZombies', (token) => { reaped.push(token); return 1; });
    ProcessReaper.reapUntrackedLedgerOrphans();

    assert.deepStrictEqual(reaped, ['dead']);
    assert.deepStrictEqual(fs.readdirSync(dir).sort(), Object.keys(entries).map((n) => `${n}.session`).sort());
});

test('only a chromium with exactly this argument is a session process', (t) => {
    const proc = tempDir(t);
    const flag = '--termux-session-id=abc';
    const processes = {
        11: ['/usr/lib/chromium/chrome', '--headless', flag],
        12: ['/system/bin/linker64', '/data/data/com.termux/files/usr/lib/chromium/chrome', flag],
        13: [`/usr/lib/chromium/chrome --type=renderer ${flag}`],
        14: ['grep', flag],
        15: ['nano', '/tmp/chrome', flag],
        16: ['chrome', `${flag}def`],
        17: ['sh', '-c', `pgrep -f ${flag}`]
    };
    for (const [pid, argv] of Object.entries(processes)) {
        fs.mkdirSync(path.join(proc, pid));
        fs.writeFileSync(path.join(proc, pid, 'cmdline'), argv.join('\0') + '\0');
    }
    const root = ProcessReaper._procRoot;
    ProcessReaper._procRoot = proc;
    t.after(() => { ProcessReaper._procRoot = root; });
    assert.deepStrictEqual(ProcessReaper.discoverSessionPids('abc').sort(), [11, 12, 13]);
});

const host = (body) => `
const { ProcessReaper } = require(${lib('reaper.js')});
ProcessReaper.reapSessionZombies = () => { require('fs').writeSync(1, 'CLEANED'); return 0; };
${body}`;

test('an unhandled rejection still ends the program, after cleaning up', (t) => {
    const r = run(t, host(''), ['-e', "ProcessReaper = require(" + lib('reaper.js') + ").ProcessReaper; ProcessReaper.registerSessionToken('t1'); Promise.reject(new Error('host-error'));"]);
    assert.strictEqual(r.status, 1, r.stderr);
    assert.match(r.stderr, /host-error/);
    assert.match(r.stdout, /CLEANED/);
});

test('the host keeps deciding what its own errors do', (t) => {
    const script = `const { ProcessReaper } = require(${lib('reaper.js')});
        process.on('uncaughtException', () => { setTimeout(() => console.log('STILL RUNNING'), 10); });
        ProcessReaper.registerSessionToken('t2');
        throw new Error('handled-by-host');`;
    const r = run(t, host(''), ['-e', script]);
    assert.strictEqual(r.status, 0, r.stderr);
    assert.match(r.stdout, /STILL RUNNING/);
});

test('standaloneMode launches: no profile argument, which Playwright refuses', async (t) => {
    tempDir(t);
    const { launch } = require('../lib/browser');
    const chromium = {
        launch: async (o) => {
            assert.ok(!o.args.some((a) => a.startsWith('--user-data-dir')));
            return { on: () => {} };
        }
    };
    assert.ok(await launch({ chromium }, { standaloneMode: true }));
});

test('crawl: a failed navigation is one line, exit 1, browser closed', (t) => {
    const goto = "throw new Error('net::ERR_NAME_NOT_RESOLVED\\nCall log:\\n  - x');";
    const r = run(t, fakePlaywright(goto), [cli, 'crawl', 'http://no.such.host.invalid']);
    assert.strictEqual(r.status, 1, r.stderr);
    assert.strictEqual(r.stderr.trim().split('\n').length, 1, r.stderr);
    assert.match(r.stdout, /CLOSED/);
});

test('crawl: Ctrl+C is one line and exit 130', (t) => {
    const goto = "process.emit('SIGINT'); await new Promise(() => {});";
    const r = run(t, fakePlaywright(goto), [cli, 'crawl', 'http://example.invalid']);
    assert.strictEqual(r.status, 130, r.stderr);
    assert.strictEqual(r.stderr.trim(), '[-] Interrupted.');
});

test('crawl: a wrong argument is refused', (t) => {
    const r = run(t, fakePlaywright(''), [cli, 'crawl', 'http://example.invalid', '--timeout', 'soon']);
    assert.strictEqual(r.status, 1);
    assert.match(r.stderr, /--timeout/);
});

test('install --help installs nothing', (t) => {
    const r = run(t, '', [cli, 'install', '--help']);
    assert.strictEqual(r.status, 0);
    assert.match(r.stdout, /Usage:/);
    assert.doesNotMatch(r.stdout, /Auto-Installer/);
});

test('doctor exits 1 when Chromium is missing', (t) => {
    const preload = `require(${lib('platform.js')}).findChromiumBinary = () => { throw new Error('none'); };`;
    const r = run(t, preload, [cli, 'doctor']);
    assert.strictEqual(r.status, 1, r.stdout);
    assert.match(r.stdout, /UNHEALTHY/);
});

test('an argument value keeps its "="', () => {
    const { buildChromiumArgs } = require('../lib/browser');
    const flag = '--proxy-pac-url=http://h/p.pac?a=b';
    assert.ok(buildChromiumArgs({ args: [flag] }).includes(flag));
});

test('a closed or failed browser is no longer tracked', async (t) => {
    tempDir(t);
    const { launch } = require('../lib/browser');
    t.mock.method(ProcessReaper, 'reapSessionZombies', () => 0);
    const before = ProcessReaper._trackedSessions.size;
    let disconnected;
    await launch({ chromium: { launch: async () => ({ on: (_, cb) => { disconnected = cb; } }) } });
    disconnected();
    await assert.rejects(launch({ chromium: { launch: async () => { throw new Error('no browser'); } } }));
    assert.strictEqual(ProcessReaper._trackedSessions.size, before);
});

test('a live session of another worker thread is kept, one of an earlier process with our PID is not', (t) => {
    const dir = path.join(tempDir(t), '.tp_ledger');
    fs.mkdirSync(dir);
    const now = Date.now() / 1000;
    fs.writeFileSync(path.join(dir, 'worker.session'), `${process.pid}\npid=${process.pid}\ntime=${now}\n`);
    fs.writeFileSync(path.join(dir, 'earlier.session'), `${process.pid}\npid=${process.pid}\ntime=${now - 86400}\n`);
    const reaped = [];
    t.mock.method(ProcessReaper, 'reapSessionZombies', (token) => { reaped.push(token); return 1; });
    ProcessReaper.reapUntrackedLedgerOrphans();
    assert.deepStrictEqual(reaped, ['earlier']);
    assert.deepStrictEqual(fs.readdirSync(dir), ['worker.session']);
});
