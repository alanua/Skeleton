'use strict';
const assert = require('node:assert/strict');
const cp = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const root = __dirname;
const manifest = require('./baseline-manifest.json');
const generated = path.join(root, 'generated');
const assetDir = path.join(generated, 'assets');
const baselineDir = path.join(generated, 'baseline');
fs.mkdirSync(assetDir, { recursive: true });
fs.mkdirSync(baselineDir, { recursive: true });

function git(args) {
  const out = cp.spawnSync('git', args, { cwd: path.resolve(root, '../..'), encoding: 'utf8' });
  if (out.status !== 0) throw new Error(out.stderr.trim() || `git ${args[0]} failed`);
  return out.stdout;
}
for (const item of manifest.files) {
  const spec = `${item.commit}:${item.repositoryPath}`;
  const bytes = Buffer.from(git(['show', spec]));
  const actual = cp.spawnSync('git', ['hash-object', '--stdin'], { input: bytes, encoding: 'utf8' });
  assert.equal(actual.status, 0, actual.stderr);
  assert.equal(actual.stdout.trim(), item.gitBlob, `baseline drift: ${spec}`);
  fs.writeFileSync(path.join(root, item.fixturePath), bytes, { flag: 'w' });
}
const panelPath = path.join(baselineDir, 'panel.html');
const panel = fs.readFileSync(panelPath, 'utf8')
  .replace('</head>', '<link rel="stylesheet" href="exo-stable-v1.css"></head>')
  .replace('</body>', '<script src="exo-state-v1.js"></script><script src="../../baseline-driver.js"></script></body>');
fs.writeFileSync(path.join(baselineDir, 'comparison.html'), panel);

function copyChecked(source, destination, needles) {
  if (!source || !fs.existsSync(source)) throw new Error(`missing local asset: ${source || '(unset)'}`);
  const data = fs.readFileSync(source);
  const text = data.toString('utf8', 0, Math.min(data.length, 8192));
  for (const needle of needles) assert.ok(text.includes(needle), `${source} is not expected ${needle}`);
  fs.writeFileSync(destination, data);
  return { file: path.basename(destination), sha256: crypto.createHash('sha256').update(data).digest('hex') };
}

const ko = process.env.KNOCKOUT_JS || path.join(root, 'node_modules/knockout/build/output/knockout-latest.js');
const pure = process.env.PURECSS_CSS || path.join(root, 'node_modules/purecss/build/pure-min.css');
const pureGrid = process.env.PURECSS_GRID_CSS || path.join(root, 'node_modules/purecss/build/grids-responsive-min.css');
const receipts = [
  copyChecked(ko, path.join(assetDir, 'knockout-3.5.3.js'), ['Knockout JavaScript library v3.5.3']),
  copyChecked(pure, path.join(assetDir, 'pure-3.1.0.min.css'), ['Pure v3.1.0']),
  copyChecked(pureGrid, path.join(assetDir, 'pure-grids-responsive-3.1.0.min.css'), ['Pure v3.1.0'])
];
fs.writeFileSync(path.join(generated, 'asset-receipt.json'), JSON.stringify({ offlineRuntime: true, receipts }, null, 2) + '\n');
console.log('verified immutable baselines and copied pinned local browser assets');
