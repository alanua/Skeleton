'use strict';
var assert = require('node:assert');
var fs = require('node:fs');
var vm = require('node:vm');

var documentStub = {
  readyState: 'loading',
  body: {},
  addEventListener: function () {},
  querySelectorAll: function () { return []; }
};
var context = { document: documentStub, MutationObserver: null };
vm.createContext(context);
vm.runInContext(fs.readFileSync('web/exo-metro/panel-mode-slider-polish.js', 'utf8'), context);
var polish = context.ExoPanelPolish;

assert.strictEqual(polish.authoritativeLabel({kind: 'desk', fresh: true, available: true, brightness: 20}), '20%');
assert.strictEqual(polish.authoritativeLabel({kind: 'desk', fresh: true, available: true, brightness: 60}), '60%');
assert.strictEqual(polish.authoritativeLabel({kind: 'desk', fresh: true, available: true, brightness: 100}), '100%');
assert.strictEqual(polish.authoritativeLabel({kind: 'desk', fresh: true, available: true, brightness: 59}), 'Режими');
assert.strictEqual(polish.authoritativeLabel({kind: 'desk', fresh: false, available: true, brightness: 60}), 'Режими');
assert.strictEqual(polish.authoritativeLabel({kind: 'wled', fresh: true, available: true, effect: '  Aurora  '}), '  Aurora  ');
assert.strictEqual(polish.authoritativeLabel({kind: 'wled', fresh: true, available: false, effect: 'Aurora'}), 'Режими');
assert.strictEqual(polish.authoritativeLabel({kind: 'wled', fresh: true, available: true, effect: ''}), 'Режими');

function Node(text) {
  this.textContent = text || '';
  this.className = '';
  this.attrs = {};
  this.parentNode = null;
  this.nextSibling = null;
  this.children = [];
  this.listener = null;
}
Node.prototype.getAttribute = function (name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; };
Node.prototype.appendChild = function (node) {
  var old = this.children.indexOf(node), i;
  if (old !== -1) { this.children.splice(old, 1); }
  this.children.push(node);
  node.parentNode = this;
  for (i = 0; i < this.children.length; i += 1) { this.children[i].nextSibling = this.children[i + 1] || null; }
};
Node.prototype.removeChild = function (node) { this.children.splice(this.children.indexOf(node), 1); node.parentNode = null; };

var group = new Node(), range = new Node();
group.className = 'video-seek';
range.parentNode = group;
range.disabled = true;
polish.decorateSliders({querySelectorAll: function () { return [range]; }});
assert.ok(/exo-slider-group/.test(group.className));
assert.ok(/is-disabled/.test(group.className));
range.disabled = false;
polish.decorateSliders({querySelectorAll: function () { return [range]; }});
assert.ok(!/is-disabled/.test(group.className));

var list = new Node(), all = new Node('Усі режими'), preset = new Node('20%'), alarm = new Node('Alarm');
all.listener = function () { return 'preserved'; };
list.appendChild(all); list.appendChild(preset); list.appendChild(alarm);
list.querySelectorAll = function () { return this.children.slice(); };
polish.finishModeLists({querySelectorAll: function () { return [list]; }});
assert.strictEqual(list.children[list.children.length - 1], all);
assert.strictEqual(all.listener(), 'preserved');
assert.ok(/exo-mode-list-final/.test(all.className));

var parent = new Node(), close = new Node('close');
close.listener = function () { throw new Error('removed listener must not remain reachable'); };
parent.appendChild(close);
polish.removeCloseControls({querySelectorAll: function () { return [close]; }});
assert.strictEqual(parent.children.length, 0);
assert.strictEqual(close.parentNode, null);

console.log('exo panel polish: sliders, authoritative labels, mode ordering and close removal OK');
