/**
 * Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
 * SPDX-License-Identifier: Apache-2.0 OR Commercial-License
 */
/**
 * AMV-Playwright: Production-grade Playwright & Chromium runtime optimizer for Android Termux.
 * Node.js / JavaScript Edition
 * @license MIT
 */

'use strict';

const platform = require('./platform');
const reaper = require('./reaper');
const stealth = require('./stealth');
const physics = require('./physics');
const mobile = require('./mobile');
const waf = require('./waf');
const browser = require('./browser');

// One assignment per name: Node finds the names for ESM `import { ... }` by reading these lines.

exports.version = require('../package.json').version;

// Platform detection
exports.isTermux = platform.isTermux;
exports.getCpuArchitecture = platform.getCpuArchitecture;
exports.getAndroidSdkVersion = platform.getAndroidSdkVersion;
exports.findChromiumBinary = platform.findChromiumBinary;
exports.findNodeBinary = platform.findNodeBinary;
exports.getInstalledChromiumVersion = platform.getInstalledChromiumVersion;
exports.checkPreflightStorage = platform.checkPreflightStorage;

// Process & Session Management
exports.ProcessReaper = reaper.ProcessReaper;
exports.TermuxWakeLock = reaper.TermuxWakeLock;

// Anti-Bot & Stealth Core
exports.STEALTH_INIT_SCRIPT = stealth.STEALTH_INIT_SCRIPT;
exports.generateStealthScript = stealth.generateStealthScript;
exports.setupStealthContext = stealth.setupStealthContext;
exports.CanvasNoiseInjector = stealth.CanvasNoiseInjector;
exports.AudioNoiseInjector = stealth.AudioNoiseInjector;
exports.StealthEngine = stealth.StealthEngine;
exports.applyCoreBundlePatch = require('./patcher').applyCoreBundlePatch;

// Physics & Interaction Engine
exports.CubicBezierTrajectory = physics.CubicBezierTrajectory;
exports.HumanMouse = physics.HumanMouse;
exports.HumanKeyboard = physics.HumanKeyboard;
exports.randomGaussian = physics.randomGaussian;

// Mobile IP Rotator
exports.RotationMode = mobile.RotationMode;
exports.CellularIpRotator = mobile.CellularIpRotator;
exports.DEFAULT_IP_ENDPOINTS = mobile.DEFAULT_IP_ENDPOINTS;

// WAF & Bot Challenges
exports.WafChallengeType = waf.WafChallengeType;
exports.TurnstileEvaluator = waf.TurnstileEvaluator;
exports.CLOUDFLARE_SELECTORS = waf.CLOUDFLARE_SELECTORS;

// Browser Launchers & Memory
exports.buildChromiumArgs = browser.buildChromiumArgs;
exports.launch = browser.launch;
exports.blockHeavyResources = browser.blockHeavyResources;
exports.forceGarbageCollection = browser.forceGarbageCollection;
exports.BrowserBuilder = browser.BrowserBuilder;

// Direct Socket DNS & Tunnel Proxy
exports.TunnelProxy = require('./tunnel').TunnelProxy;
exports.queryDnsA = require('./tunnel').queryDnsA;

// Diagnostics & Doctor Aliases
exports.doctor = () => {
    const bin = platform.findChromiumBinary();
    const node = platform.findNodeBinary();
    return !!(bin && node);
};
exports.runDoctorHealthCheck = () => {
    const bin = platform.findChromiumBinary();
    const node = platform.findNodeBinary();
    return !!(bin && node);
};
