'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const manifest = require('./baseline-manifest.json');
const state = manifest.files[0];
const source = fs.readFileSync(0, 'utf8');
assert.ok(source.includes('root.ExoStableState'), 'verified baseline source required on stdin');
const context = {};
vm.createContext(context);
vm.runInContext(source, context);

function makeLamp(initial) {
  const frames = [], sends = [];
  const widget = new context.ExoStableState.Widget({
    root: {}, initial: { value: initial, pending: false, error: '', status: 'online' },
    render(s) { frames.push({ value: s.value, pending: s.pending, error: s.error }); }
  });
  function release(value) {
    widget.preview(value);
    widget.commit((sent, token) => { sends.push({ value: sent, token }); });
  }
  return { widget, frames, sends, release };
}
const lamp = makeLamp(10);
lamp.release(30);
lamp.release(80);
assert.deepEqual(lamp.sends.map(x => x.value), [30], 'second release must queue before first response');
assert.deepEqual(lamp.frames.at(-1), { value: 80, pending: true, error: '' });
lamp.widget.resolve(lamp.sends[0].token, { ok: true, appliedValue: 30, sequence: 1 });
assert.deepEqual(lamp.sends.map(x => x.value), [30, 80], 'actual sends must preserve latest release');
assert.deepEqual(lamp.frames.at(-1), { value: 80, pending: true, error: '' });
lamp.widget.resolve(lamp.sends[1].token, { ok: false, error: 'device offline' });
assert.equal(lamp.frames.at(-1).error, 'device offline');
lamp.release(70);
lamp.widget.resolve(lamp.sends[2].token, { ok: true, appliedValue: 70, sequence: 2 });
assert.deepEqual(lamp.frames.at(-1), { value: 70, pending: false, error: '' });
assert.equal(lamp.sends.length, 3, 'no duplicate sends');
console.log(JSON.stringify({ baselineBlob: state.gitBlob, rapidReleaseSends: [30, 80], intermediateFrame: { value: 80, pending: true }, offlineRecovery: true }));
