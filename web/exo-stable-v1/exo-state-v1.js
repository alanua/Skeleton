/* Classic ES5 widget-local state/render contract. No transport or global layout work. */
(function (root) {
  'use strict';
  function text(node, value) {
    value = value == null ? '' : String(value);
    if (node && node.textContent !== value) { node.textContent = value; }
  }
  function attr(node, name, value) {
    value = String(value);
    if (node && node.getAttribute(name) !== value) { node.setAttribute(name, value); }
  }
  function className(node, value) {
    if (node && node.className !== value) { node.className = value; }
  }
  function copy(source) {
    var out = {}, key;
    source = source || {};
    for (key in source) { if (Object.prototype.hasOwnProperty.call(source, key)) { out[key] = source[key]; } }
    return out;
  }
  function Widget(options) {
    if (!options || !options.root || typeof options.render !== 'function') { throw new Error('widget root and render are required'); }
    this.root = options.root;
    this.renderFn = options.render;
    this.state = copy(options.initial);
    this.sequence = -1;
    this.interaction = null;
    this.pending = null;
    this.renderFn(this.state, this.helpers());
  }
  Widget.prototype.helpers = function () { return { text: text, attr: attr, className: className }; };
  Widget.prototype.receive = function (next, sequence) {
    if (typeof sequence !== 'number' || sequence <= this.sequence) { return false; }
    this.sequence = sequence;
    if ((this.interaction || this.pending) && next && next.value != null) {
      next = copy(next);
      delete next.value;
    }
    var key, changed = false;
    for (key in next) {
      if (Object.prototype.hasOwnProperty.call(next, key) && this.state[key] !== next[key]) {
        this.state[key] = next[key]; changed = true;
      }
    }
    if (changed) { this.renderFn(this.state, this.helpers()); }
    return changed;
  };
  Widget.prototype.begin = function () {
    if (this.interaction) { return; }
    this.interaction = { original: this.state.value, preview: this.state.value };
  };
  Widget.prototype.preview = function (value) {
    if (!this.interaction) { this.begin(); }
    this.interaction.preview = value;
    if (this.state.value !== value) { this.state.value = value; this.renderFn(this.state, this.helpers()); }
  };
  Widget.prototype.commit = function (send) {
    if (!this.interaction || this.pending) { return null; }
    var token = { value: this.interaction.preview, afterSequence: this.sequence };
    this.interaction = null; this.pending = token;
    this.state.pending = true; this.state.error = '';
    this.renderFn(this.state, this.helpers());
    send(token.value, token);
    return token;
  };
  Widget.prototype.resolve = function (token, result) {
    if (this.pending !== token) { return false; }
    this.pending = null; this.state.pending = false;
    if (!result || result.ok !== true) {
      this.state.error = result && result.error ? String(result.error) : 'Update failed';
    } else {
      this.state.error = '';
      if (result.appliedValue != null) { this.state.value = result.appliedValue; }
      if (typeof result.sequence === 'number' && result.sequence > this.sequence) { this.sequence = result.sequence; }
    }
    this.renderFn(this.state, this.helpers());
    return true;
  };
  root.ExoStableState = { Widget: Widget, text: text, attr: attr, className: className };
}(this));
