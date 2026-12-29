// SPDX-License-Identifier: Apache-2.0 OR Commercial-License
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const { pathToFileURL } = require('url');

test('ES module named imports see every export', async () => {
    const cjs = require('../lib/index.js');
    const esm = await import(pathToFileURL(path.join(__dirname, '..', 'lib', 'index.js')).href);
    assert.deepStrictEqual(Object.keys(cjs).filter((name) => !(name in esm)), []);
    assert.strictEqual(typeof esm.launch, 'function');
});

test('launch(options) uses the options', async () => {
    const seen = [];
    const Module = require('module');
    const load = Module._load;
    Module._load = function (request, ...rest) {
        if (request === 'playwright') {
            return { chromium: { launch: async (o) => { seen.push(o); return { on: () => {} }; } } };
        }
        return load.call(this, request, ...rest);
    };
    try {
        const { launch } = require('../lib/browser');
        await launch({ headless: false, lowMemoryMode: true });
    } finally {
        Module._load = load;
    }
    assert.strictEqual(seen[0].headless, false);
    assert.ok(seen[0].args.includes('--renderer-process-limit=1'));
});
