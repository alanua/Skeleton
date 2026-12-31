'use strict';
var assert = require('node:assert');
var fs = require('node:fs');
var vm = require('node:vm');
var context = {};
vm.createContext(context);
vm.runInContext(fs.readFileSync('web/exo-stable-v1/exo-state-v1.js', 'utf8'), context);
vm.runInContext(fs.readFileSync('web/exo-stable-v1/exo-adapter-v1.js', 'utf8'), context);

function node() {
  return { textContent: '', className: '', attrs: {}, writes: 0,
    getAttribute: function (name) { return this.attrs[name] == null ? null : this.attrs[name]; },
    setAttribute: function (name, value) { this.attrs[name] = value; this.writes += 1; } };
}
function makeWidget(name) {
  var root = node(), value = node(), status = node(), error = node(), renders = 0;
  var widget = new context.ExoStableState.Widget({ root: root, initial: { value: 0, status: 'online', error: '', pending: false }, render: function (state, h) {
    renders += 1; h.text(value, state.value); h.text(status, state.pending ? 'pending' : state.status); h.text(error, state.error); h.attr(root, 'data-widget', name);
  }});
  return { widget: widget, root: root, value: value, status: status, error: error, renders: function () { return renders; } };
}

var names = ['weather', 'calendar', 'transit', 'news', 'light1', 'light2', 'light3', 'light4', 'tv', 'printer'];
var widgets = {}, roots = {}, i;
for (i = 0; i < names.length; i += 1) { widgets[names[i]] = makeWidget(names[i]); roots[names[i]] = widgets[names[i]].root; }
var requests = [], callbacks = [];
var adapter = new context.ExoStableAdapter({ session: 'session', csrf: 'csrf', maxRetries: 2, request: function (request, callback) { requests.push(request); callbacks.push(callback); } });

/* Thirty-one seconds of independent polling; responses update only their widget. */
for (i = 1; i <= 31; i += 1) {
  names.slice(0, 4).forEach(function (name, index) {
    adapter.poll(widgets[name].widget, '/' + name, function (error) { assert.ifError(error); });
    callbacks.shift()(null, { sequence: i, state: { value: i * 10 + index, status: i === 15 ? 'offline' : 'online' } });
  });
}
assert.strictEqual(widgets.weather.value.textContent, '310');
assert.strictEqual(widgets.calendar.value.textContent, '311');
assert.strictEqual(widgets.light2.value.textContent, '0');

/* A drag owns its preview even while a newer poll arrives. */
var light = widgets.light1.widget, sentToken, sentValue;
light.begin(); light.preview(73);
assert.strictEqual(widgets.light1.value.textContent, '73');
assert.strictEqual(light.receive({ value: 12, status: 'online' }, 50), false);
assert.strictEqual(widgets.light1.value.textContent, '73');
var token = light.commit(function (value, pending) { sentValue = value; sentToken = pending; });
assert.strictEqual(sentValue, 73); assert.strictEqual(sentToken, token);
assert.strictEqual(widgets.light1.status.textContent, 'pending');
light.receive({ value: 9, status: 'online' }, 51);
assert.strictEqual(widgets.light1.value.textContent, '73');
/* Stale or unrelated completion cannot snap the thumb. */
assert.strictEqual(light.resolve({}, { ok: true, appliedValue: 1 }), false);
assert.strictEqual(widgets.light1.value.textContent, '73');
light.resolve(token, { ok: true, appliedValue: 70, sequence: 52 });
assert.strictEqual(widgets.light1.value.textContent, '70');

/* Commit transport retains session/CSRF and reports actual failure. */
light.begin(); light.preview(35);
token = light.commit(function (value, pending) {
  adapter.commitBrightness(light, '/lights/1/brightness', value, pending, function () {});
});
assert.strictEqual(requests[requests.length - 1].session, 'session');
assert.strictEqual(requests[requests.length - 1].csrf, 'csrf');
assert.strictEqual(requests[requests.length - 1].body.brightness, 35);
callbacks.shift()(new Error('offline'));
assert.strictEqual(widgets.light1.error.textContent, 'offline');
assert.strictEqual(widgets.light1.value.textContent, '35');

/* Out-of-order poll data is ignored and every root remains the original node. */
assert.strictEqual(light.receive({ value: 2 }, 49), false);
names.forEach(function (name) { assert.strictEqual(widgets[name].root, roots[name]); });
console.log('exo stable state: 31 cycles, drag, pending, result, failure, identity OK');
