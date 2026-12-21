'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = __dirname;
const manifest = require('./baseline-manifest.json');
assert.deepEqual(manifest.files.map(item => item.gitBlob), ['fdcb834d45e69bcddd1309c57a617058f63868a1','fcbda2f0142763730b0fd238e83f253c16fc9ab7','0cad4b21ff491c5fb640e425a945b1f7ec0c4d9e']);
const pkg = require('./package.json');
assert.equal(pkg.devDependencies.knockout, '3.5.3');
assert.equal(pkg.devDependencies.purecss, '3.1.0');
assert.equal(pkg.devDependencies['@playwright/test'], '1.57.0');
for (const file of ['candidate.html', 'candidate.js', 'candidate.css', 'browser-comparison.cjs']) {
  assert.ok(fs.statSync(path.join(root, file)).size > 100, `${file} missing`);
}
const html = fs.readFileSync(path.join(root, 'candidate.html'), 'utf8');
assert.ok(html.includes('pure-grids-responsive-3.1.0.min.css'));
assert.ok(html.includes('knockout-3.5.3.js'));
assert.ok(!/https?:\/\//.test(html), 'runtime URLs are forbidden');
const candidate = fs.readFileSync(path.join(root, 'candidate.js'), 'utf8');
assert.ok(candidate.includes("window.ko.version !== '3.5.3'"));
assert.ok(candidate.includes('ko.observable'));
console.log('comparison inputs: blob IDs and exact dependency pins OK');
