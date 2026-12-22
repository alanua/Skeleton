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
    this.confirmedValue = this.state.value;
    this.releasedValue = this.state.value;
    this.sequence = -1;
    this.interaction = null;
    this.pending = null;
    this.queued = null;
    this.renderFn(this.state, this.helpers());
  }
  Widget.prototype.helpers = function () { return { text: text, attr: attr, className: className }; };
  Widget.prototype._render = function () { this.renderFn(this.state, this.helpers()); };
  Widget.prototype._visibleValue = function () {
    if (this.interaction) { return this.interaction.preview; }
    if (this.queued) { return this.queued.value; }
    if (this.pending) { return this.pending.value; }
    return this.releasedValue;
  };
  Widget.prototype.receive = function (next, sequence) {
    if (typeof sequence !== 'number' || sequence <= this.sequence) { return false; }
    this.sequence = sequence;
    next = next || {};
    if (next.value != null) {
      this.confirmedValue = next.value;
      if (!this.interaction && !this.pending && !this.queued) { this.releasedValue = next.value; }
      next = copy(next);
      delete next.value;
    }
    var key, changed = false;
    for (key in next) {
      if (Object.prototype.hasOwnProperty.call(next, key) && this.state[key] !== next[key]) {
        this.state[key] = next[key]; changed = true;
      }
    }
    var visible = this._visibleValue();
    if (this.state.value !== visible) { this.state.value = visible; changed = true; }
    if (changed) { this._render(); }
    return changed;
  };
  Widget.prototype.begin = function () {
    if (this.interaction) { return; }
    this.interaction = { original: this._visibleValue(), preview: this._visibleValue() };
  };
  Widget.prototype.preview = function (value) {
    if (!this.interaction) { this.begin(); }
    this.interaction.preview = value;
    if (this.state.value !== value) { this.state.value = value; this._render(); }
  };
  Widget.prototype._dispatch = function (token, clearError) {
    var cancellation;
    this.pending = token;
    this.state.pending = true;
    if (clearError) { this.state.error = ''; }
    this.state.value = this._visibleValue();
    this._render();
    try {
      cancellation = token.send(token.value, token);
      if (typeof cancellation === 'function') { token.cancelRequest = cancellation; }
      else if (cancellation && typeof cancellation.abort === 'function') { token.cancelRequest = function () { cancellation.abort(); }; }
      else if (cancellation && typeof cancellation.cancel === 'function') { token.cancelRequest = function () { cancellation.cancel(); }; }
    } catch (error) {
      this.resolve(token, { ok: false, error: error && error.message ? error.message : String(error) });
    }
    return token;
  };
  Widget.prototype.commit = function (send) {
    if (!this.interaction) { return null; }
    if (typeof send !== 'function') { throw new Error('commit send is required'); }
    var token = { value: this.interaction.preview, afterSequence: this.sequence, send: send };
    this.interaction = null;
    this.releasedValue = token.value;
    this.state.error = '';
    if (this.pending) {
      this.queued = token.value === this.pending.value ? null : token;
      this.state.value = this._visibleValue();
      this._render();
      return token;
    }
    this.queued = null;
    return this._dispatch(token, true);
  };
  Widget.prototype._dispatchQueued = function () {
    var token = this.queued;
    this.queued = null;
    if (!token) { return; }
    if (token.value === this.confirmedValue) {
      this.state.value = this._visibleValue();
      this._render();
      return;
    }
    token.afterSequence = this.sequence;
    this._dispatch(token, false);
  };
  Widget.prototype.resolve = function (token, result) {
    if (this.pending !== token) { return false; }
    this.pending = null;
    this.state.pending = false;
    if (!result || result.ok !== true) {
      this.state.error = result && result.error ? String(result.error) : 'Update failed';
    } else if (result.appliedValue == null || typeof result.sequence !== 'number' || result.sequence <= token.afterSequence || result.sequence <= this.sequence) {
      this.state.error = 'Invalid update readback';
    } else {
      this.state.error = '';
      this.confirmedValue = result.appliedValue;
      this.sequence = result.sequence;
      if (!this.queued) { this.releasedValue = result.appliedValue; }
    }
    this.state.value = this._visibleValue();
    this._render();
    this._dispatchQueued();
    return true;
  };
  Widget.prototype.cancel = function (token, reason) {
    if (!token && this.interaction) {
      this.interaction = null;
      this.state.value = this._visibleValue();
      this._render();
      return true;
    }
    if (this.pending !== token) { return false; }
    this.pending = null;
    token.cancelled = true;
    if (token.cancelRequest) { try { token.cancelRequest(); } catch (ignore) {} }
    this.state.pending = false;
    this.state.error = reason == null ? 'Update cancelled' : String(reason);
    this.state.value = this._visibleValue();
    this._render();
    this._dispatchQueued();
    return true;
  };
  root.ExoStableState = { Widget: Widget, text: text, attr: attr, className: className };
}(this));
