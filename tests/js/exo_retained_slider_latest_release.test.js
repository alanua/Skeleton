'use strict';
var assert = require('node:assert');
var childProcess = require('node:child_process');
var fs = require('node:fs');
var vm = require('node:vm');
var context = {};
var sourceResult = process.env.EXO_STATE_GIT_BLOB ?
  childProcess.spawnSync('git', ['show', process.env.EXO_STATE_GIT_BLOB], { encoding: 'utf8' }) : null;
var source = sourceResult ? sourceResult.stdout :
  fs.readFileSync(process.env.EXO_STATE_SOURCE || 'web/exo-stable-v1/exo-state-v1.js', 'utf8');
if (!source) { throw new Error('unable to load Exo state source'); }
vm.createContext(context);
vm.runInContext(source, context);

function Element(value) {
  this.value = value == null ? '' : String(value);
  this.textContent = '';
  this.className = '';
  this.attrs = {};
  this.listeners = {};
}
Element.prototype.addEventListener = function (name, listener) { this.listeners[name] = listener; };
Element.prototype.dispatch = function (name) { this.listeners[name]({ target: this }); };
Element.prototype.getAttribute = function (name) { return this.attrs[name] == null ? null : this.attrs[name]; };
Element.prototype.setAttribute = function (name, value) { this.attrs[name] = String(value); };

function lamp(name, initial) {
  var root = new Element(), slider = new Element(initial), label = new Element(), error = new Element();
  var trace = [], sends = [], widget = new context.ExoStableState.Widget({
    root: root,
    initial: { value: initial, pending: false, error: '', status: 'online' },
    render: function (state, h) {
      slider.value = String(state.value);
      h.text(label, state.value);
      h.text(error, state.error);
      h.attr(root, 'aria-busy', state.pending);
      trace.push([state.value, state.pending, state.error]);
    }
  });
  function send(value, token) {
    var request = { value: value, token: token, cancelled: false };
    sends.push(request);
    return function () { request.cancelled = true; };
  }
  slider.addEventListener('input', function () { widget.preview(Number(slider.value)); });
  slider.addEventListener('change', function () { widget.commit(send); });
  return { name: name, root: root, slider: slider, label: label, error: error, widget: widget, sends: sends, trace: trace };
}
function frame(lamp, value, pending, error) {
  assert.deepStrictEqual(lamp.trace[lamp.trace.length - 1], [value, pending, error || '']);
  assert.strictEqual(lamp.slider.value, String(value));
  assert.strictEqual(lamp.label.textContent, String(value));
}
function release(lamp, value) { lamp.slider.value = String(value); lamp.slider.dispatch('input'); lamp.slider.dispatch('change'); }

var a = lamp('a', 10), b = lamp('b', 60);

/* Exact defect: the old implementation drops 80 because commit returns while 40 is pending. */
release(a, 40);
release(a, 80);
assert.deepStrictEqual(a.sends.map(function (item) { return item.value; }), [40]);
frame(a, 80, true);
a.widget.resolve(a.sends[0].token, { ok: true, appliedValue: 40, sequence: 1 });
assert.deepStrictEqual(a.sends.map(function (item) { return item.value; }), [40, 80]);
frame(a, 80, true);

/* Multiple releases coalesce; replies and polls cannot replace a newer drag/release. */
release(a, 70);
release(a, 90);
assert.deepStrictEqual(a.sends.map(function (item) { return item.value; }), [40, 80]);
assert.strictEqual(a.widget.receive({ value: 41, status: 'online' }, 2), false);
frame(a, 90, true);
a.widget.resolve(a.sends[1].token, { ok: true, appliedValue: 80, sequence: 3 });
assert.deepStrictEqual(a.sends.map(function (item) { return item.value; }), [40, 80, 90]);
a.widget.preview(95);
a.widget.resolve(a.sends[2].token, { ok: true, appliedValue: 90, sequence: 4 });
frame(a, 95, false);
release(a, 95);
assert.deepStrictEqual(a.sends.map(function (item) { return item.value; }), [40, 80, 90, 95]);

/* Duplicate/stale callbacks and stale reads are inert. */
assert.strictEqual(a.widget.resolve(a.sends[1].token, { ok: true, appliedValue: 1, sequence: 99 }), false);
assert.strictEqual(a.widget.receive({ value: 1 }, 3), false);
frame(a, 95, true);

/* Failure is rendered, then a later gesture recovers. Invalid success is not confirmation. */
a.widget.resolve(a.sends[3].token, { ok: false, error: 'lamp offline' });
frame(a, 95, false, 'lamp offline');
release(a, 75);
a.widget.resolve(a.sends[4].token, { ok: true, appliedValue: 75 });
frame(a, 75, false, 'Invalid update readback');
release(a, 76);
a.widget.resolve(a.sends[5].token, { ok: true, appliedValue: 76, sequence: 5 });
frame(a, 76, false);

/* Cancellation aborts transport; its late reply is ignored and the widget recovers. */
release(a, 55);
var cancelled = a.sends[6];
assert.strictEqual(a.widget.cancel(cancelled.token), true);
assert.strictEqual(cancelled.cancelled, true);
frame(a, 55, false, 'Update cancelled');
assert.strictEqual(a.widget.resolve(cancelled.token, { ok: true, appliedValue: 55, sequence: 6 }), false);
release(a, 56);
a.widget.resolve(a.sends[7].token, { ok: true, appliedValue: 56, sequence: 6 });
frame(a, 56, false);

/* A synchronous transport error is surfaced and does not strand pending state. */
a.widget.preview(57);
a.widget.commit(function () { throw new Error('send exploded'); });
frame(a, 57, false, 'send exploded');

/* Independent lamps retain independent request, sequence and render state. */
release(a, 58);
release(b, 20);
b.widget.resolve(b.sends[0].token, { ok: true, appliedValue: 20, sequence: 1 });
frame(b, 20, false);
frame(a, 58, true);
a.widget.resolve(a.sends[8].token, { ok: true, appliedValue: 58, sequence: 7 });
frame(a, 58, false);

console.log('exo retained slider: listeners, frames, coalescing, readback, failure, cancellation and two lamps OK');
