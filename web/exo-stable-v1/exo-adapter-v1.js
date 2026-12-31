/* Authenticated transport boundary. Callers supply the existing session/CSRF request. */
(function (root) {
  'use strict';
  function Adapter(options) {
    if (!options || typeof options.request !== 'function') { throw new Error('existing request transport is required'); }
    this.request = options.request;
    this.csrf = options.csrf;
    this.session = options.session;
    this.maxRetries = options.maxRetries == null ? 2 : options.maxRetries;
    this.latest = {};
  }
  Adapter.prototype.poll = function (widget, path, done, attempt) {
    var self = this;
    attempt = attempt || 0;
    this.request({ method: 'GET', path: path, session: this.session }, function (error, response) {
      if (error && attempt < self.maxRetries) { self.poll(widget, path, done, attempt + 1); return; }
      if (error || !response || typeof response.sequence !== 'number') { done(error || new Error('invalid poll response')); return; }
      if (self.latest[path] != null && response.sequence <= self.latest[path]) { done(null, false); return; }
      self.latest[path] = response.sequence;
      done(null, widget.receive(response.state || {}, response.sequence));
    });
  };
  Adapter.prototype.commitBrightness = function (widget, path, value, token, done) {
    var self = this;
    this.request({ method: 'POST', path: path, session: this.session, csrf: this.csrf, body: { brightness: value } }, function (error, response) {
      var result;
      if (error || !response || response.ok !== true) {
        result = { ok: false, error: error ? error.message : 'Device rejected update' };
      } else {
        result = { ok: true, appliedValue: response.appliedValue, sequence: response.sequence };
      }
      widget.resolve(token, result); done(error, result);
    });
  };
  root.ExoStableAdapter = Adapter;
}(this));
