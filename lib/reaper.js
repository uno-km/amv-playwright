/**
 * Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
 * SPDX-License-Identifier: Apache-2.0 OR Commercial-License
 */
/**
 * AMV-Playwright Node.js Process Reaper & Session Zombie Manager
 * Persistent Disk Ledger (.tp_ledger) + Multi-Tier Discovery
 * @license MIT
 */

'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const { execSync, spawnSync } = require('child_process');

const SESSION_FLAG_PREFIX = '--termux-session-id=';
const CHROMIUM_EXECUTABLE_NAMES = new Set([
    'chrome', 'chromium', 'chromium-browser', 'google-chrome', 'headless_shell',
    'chrome-headless-shell', 'msedge', 'chrome.exe', 'msedge.exe'
]);

/**
 * True for a Chromium executable that carries the session flag as one of its arguments.
 * A command line that only contains the text (grep, an editor, a shell) is not one.
 * @param {string[]} argv
 * @param {string} sessionToken
 */
function isSessionProcess(argv, sessionToken) {
    // Chromium children rewrite their command line into one space separated string.
    if (argv.length === 1) argv = argv[0].split(/\s+/);
    // Google Play Termux starts programs through the system linker.
    if (argv.length > 1 && /^linker(64)?$/.test(path.posix.basename(argv[0]))) argv = argv.slice(1);
    if (argv.length === 0 || !CHROMIUM_EXECUTABLE_NAMES.has(path.posix.basename(argv[0]))) return false;
    return argv.slice(1).includes(SESSION_FLAG_PREFIX + sessionToken);
}

/** Owner PID of a ledger entry, from a "pid=N" line (Python) or a bare first line (Node); 0 if unreadable. */
function readLedgerOwner(filePath) {
    let lines;
    try {
        lines = fs.readFileSync(filePath, 'utf8').split('\n').map((line) => line.trim());
    } catch (e) {
        console.warn(`[AMV-Playwright] Failed reading session file ${filePath}: ${e.message}`);
        return 0;
    }
    for (let i = 0; i < lines.length; i++) {
        let value = lines[i];
        if (value.startsWith('pid=')) value = value.slice(4).trim();
        else if (i > 0) continue;
        if (/^\d+$/.test(value) && Number(value) > 0) return Number(value);
    }
    return 0;
}

/** Whether an entry with the PID of this process is from an earlier process that had the same PID. */
function isFromBeforeThisProcess(filePath) {
    try {
        const time = Number((fs.readFileSync(filePath, 'utf8').match(/^time=([\d.]+)$/m) || [])[1]);
        return time > 0 && time < Date.now() / 1000 - process.uptime() - 1;
    } catch (e) {
        return false; // unreadable: kept
    }
}

class ProcessReaper {
    static _procRoot = '/proc';
    static _trackedPids = new Set();
    static _trackedSessions = new Set();
    static _signalsConfigured = false;

    static _getLedgerDir() {
        const base = process.env.TMPDIR || os.tmpdir();
        const dir = path.join(base, '.tp_ledger');
        try {
            if (!fs.existsSync(dir)) {
                fs.mkdirSync(dir, { recursive: true });
            }
        } catch (e) {}
        return dir;
    }

    static _writeLedgerEntry(sessionToken) {
        if (!sessionToken) return;
        try {
            const dir = this._getLedgerDir();
            const filePath = path.join(dir, `${sessionToken}.session`);
            // Bare first line for the Node reader, "pid=" line for the Python one (also in earlier releases).
            const entry = `${process.pid}\npid=${process.pid}\ntime=${Date.now() / 1000}\n`;
            fs.writeFileSync(filePath, entry, 'utf8');
        } catch (e) {
            console.warn(`[AMV-Playwright] Failed writing session file: ${e.message}`);
        }
    }

    static _removeLedgerEntry(sessionToken) {
        if (!sessionToken) return;
        try {
            const dir = this._getLedgerDir();
            const filePath = path.join(dir, `${sessionToken}.session`);
            if (fs.existsSync(filePath)) {
                fs.unlinkSync(filePath);
            }
        } catch (e) {}
    }

    /**
     * Checks if a process is alive on the OS.
     * @param {number} pid
     * @returns {boolean}
     */
    static isPidAlive(pid) {
        if (!pid || pid <= 0) return false;
        try {
            process.kill(pid, 0);
            return true;
        } catch (e) {
            return e.code === 'EPERM'; // the process exists but belongs to another user
        }
    }

    /**
     * Scans .tp_ledger directory for orphaned sessions from previous hard crashes (SIGKILL / LMK)
     * and sweeps lingering Chromium processes.
     * @returns {number} Number of reaped orphan processes.
     */
    static reapUntrackedLedgerOrphans() {
        let totalReaped = 0;
        try {
            const dir = this._getLedgerDir();
            if (!fs.existsSync(dir)) return 0;

            const files = fs.readdirSync(dir);
            for (const file of files) {
                if (!file.endsWith('.session')) continue;
                const token = file.replace(/\.session$/, '');
                const filePath = path.join(dir, file);

                if (this._trackedSessions.has(token)) continue;
                const owningPid = readLedgerOwner(filePath);

                // Only a session whose owner is known to be gone; an unreadable entry is kept.
                // A worker thread has our PID, but its own copy of this class: its sessions are alive.
                const gone = owningPid === process.pid ? isFromBeforeThisProcess(filePath) : !this.isPidAlive(owningPid);
                if (owningPid && gone) {
                    totalReaped += this.reapSessionZombies(token);
                    try {
                        fs.unlinkSync(filePath);
                    } catch (e) {}
                }
            }
        } catch (e) {}
        return totalReaped;
    }

    static registerSessionToken(token) {
        if (!token) return;
        this._trackedSessions.add(token);
        this._writeLedgerEntry(token);
        this._setupSignalHandlers();
    }

    static unregisterSessionToken(token) {
        if (!token) return;
        this._trackedSessions.delete(token);
        this._removeLedgerEntry(token);
    }

    static registerPid(pid) {
        if (pid && pid > 0) {
            this._trackedPids.add(pid);
            this._setupSignalHandlers();
        }
    }

    static unregisterPid(pid) {
        if (pid) {
            this._trackedPids.delete(pid);
        }
    }

    /** True while the ledger names a running owner, or cannot be read. */
    static sessionOwnerAlive(sessionToken) {
        const filePath = path.join(this._getLedgerDir(), `${sessionToken}.session`);
        if (!fs.existsSync(filePath)) return false;
        const owner = readLedgerOwner(filePath);
        return !owner || this.isPidAlive(owner);
    }

    /**
     * PIDs of the Chromium processes started with this session token. Reads /proc/<pid>/cmdline,
     * and asks ps only where there is no /proc.
     * @param {string} sessionToken
     * @returns {number[]} Array of PIDs
     */
    static discoverSessionPids(sessionToken) {
        if (!sessionToken) return [];
        const target = SESSION_FLAG_PREFIX + sessionToken;
        const found = new Set();

        let entries = [];
        try {
            entries = fs.readdirSync(this._procRoot).filter((entry) => /^\d+$/.test(entry));
        } catch (e) {}
        for (const entry of entries) {
            const pid = Number(entry);
            if (pid === process.pid) continue;
            let cmdline;
            try {
                cmdline = fs.readFileSync(path.join(this._procRoot, entry, 'cmdline'), 'utf8');
            } catch (e) {
                continue; // the process ended, or is not ours to read
            }
            if (cmdline.includes(target) && isSessionProcess(cmdline.split('\0').filter(Boolean), sessionToken)) {
                found.add(pid);
            }
        }
        if (entries.length > 0) return Array.from(found);

        try {
            const out = execSync('ps -A -ww -o pid,args || ps -A -o pid,args', { timeout: 1000, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
            for (const line of out.split('\n')) {
                const [first, ...argv] = line.trim().split(/\s+/);
                const pid = Number(first);
                if (pid > 0 && pid !== process.pid && isSessionProcess(argv, sessionToken)) found.add(pid);
            }
        } catch (e) {}

        return Array.from(found);
    }

    /**
     * Terminates a PID gracefully (SIGTERM -> bounded wait -> SIGKILL).
     * @param {number} pid
     * @returns {boolean} True if terminated
     */
    static terminatePidGracefully(pid) {
        if (!pid || pid === process.pid || pid === 1) return false;
        if (!this.isPidAlive(pid)) return false;

        try {
            process.kill(pid, 'SIGTERM');
        } catch (e) {
            return false;
        }

        // Wait up to 500ms
        const start = Date.now();
        while (Date.now() - start < 500) {
            if (!this.isPidAlive(pid)) return true;
            // Sleep 50ms
            const waitEnd = Date.now() + 50;
            while (Date.now() < waitEnd) {}
        }

        // Force SIGKILL if still alive
        if (this.isPidAlive(pid)) {
            try {
                process.kill(pid, 'SIGKILL');
                return true;
            } catch (e) {}
        }

        return false;
    }

    /**
     * Reaps all lingering Chromium processes tagged with session token.
     * @param {string} sessionToken
     * @returns {number}
     */
    static reapSessionZombies(sessionToken) {
        if (!sessionToken) return 0;
        const pids = this.discoverSessionPids(sessionToken);
        let killedCount = 0;
        for (const pid of pids) {
            if (this.terminatePidGracefully(pid)) {
                killedCount++;
            }
        }
        this._removeLedgerEntry(sessionToken);
        return killedCount;
    }

    /**
     * Kills all currently tracked PIDs and sessions.
     */
    static killAllTracked() {
        for (const token of Array.from(this._trackedSessions)) {
            this.reapSessionZombies(token);
        }
        this._trackedSessions.clear();

        for (const pid of Array.from(this._trackedPids)) {
            this.terminatePidGracefully(pid);
        }
        this._trackedPids.clear();
    }

    static _setupSignalHandlers() {
        if (this._signalsConfigured) return;
        this._signalsConfigured = true;

        const signals = ['SIGINT', 'SIGTERM', 'SIGHUP'];
        for (const sig of signals) {
            try {
                process.on(sig, () => {
                    ProcessReaper.killAllTracked();
                    // A program with its own handler decides itself when it ends.
                    if (process.listenerCount(sig) > 1) return;
                    process.exit(128 + (sig === 'SIGINT' ? 2 : sig === 'SIGTERM' ? 15 : 1));
                });
            } catch (e) {}
        }

        process.on('exit', () => {
            ProcessReaper.killAllTracked();
        });
        // Errors are left to the host program. When one ends the process, 'exit' above cleans up.
    }
}

/**
 * Manages Android CPU WakeLock via Termux:API
 */
class TermuxWakeLock {
    constructor(options = {}) {
        this.failSilently = options.failSilently !== false;
        this.acquired = false;
    }

    acquire() {
        try {
            const res = spawnSync('termux-wake-lock', { timeout: 3000, stdio: 'ignore' });
            if (res.status === 0) {
                this.acquired = true;
                return true;
            }
        } catch (e) {
            if (!this.failSilently) throw e;
        }
        return false;
    }

    release() {
        if (!this.acquired) return false;
        try {
            const res = spawnSync('termux-wake-unlock', { timeout: 3000, stdio: 'ignore' });
            this.acquired = false;
            return res.status === 0;
        } catch (e) {
            if (!this.failSilently) throw e;
        }
        return false;
    }
}

module.exports = {
    ProcessReaper,
    TermuxWakeLock
};
