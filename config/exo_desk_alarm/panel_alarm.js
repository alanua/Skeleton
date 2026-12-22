(function () {
  'use strict';
  var button = document.getElementById('exo-desk-alarm');
  var status = document.getElementById('exo-desk-alarm-status');
  var endpoint = '/operations/exo-desk-alarm';
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var busy = false;

  function render(enabled, failed) {
    button.setAttribute('aria-pressed', enabled ? 'true' : 'false');
    button.className = 'desk-preset exo-alarm' + (enabled ? ' is-on' : '') + (failed ? ' is-error' : '');
    status.textContent = failed ? 'Стан недоступний' : (enabled ? 'Увімкнено' : 'Вимкнено');
  }

  function request(method, body, done) {
    var xhr = new XMLHttpRequest();
    xhr.open(method, endpoint, true);
    xhr.withCredentials = true;
    xhr.setRequestHeader('Accept', 'application/json');
    if (body) { xhr.setRequestHeader('Content-Type', 'application/json'); }
    if (body && csrfMeta) { xhr.setRequestHeader('X-CSRF-Token', csrfMeta.getAttribute('content')); }
    xhr.onreadystatechange = function () {
      var value;
      if (xhr.readyState !== 4) { return; }
      if (xhr.status < 200 || xhr.status >= 300) { done(new Error('operation failed')); return; }
      try { value = JSON.parse(xhr.responseText); } catch (ignore) { done(new Error('invalid response')); return; }
      if (typeof value.enabled !== 'boolean') { done(new Error('invalid state')); return; }
      done(null, value.enabled);
    };
    xhr.onerror = function () { done(new Error('network failure')); };
    xhr.send(body ? JSON.stringify(body) : null);
  }

  function refresh() {
    request('GET', null, function (error, enabled) {
      if (error) { render(button.getAttribute('aria-pressed') === 'true', true); return; }
      render(enabled, false);
    });
  }

  button.onclick = function () {
    var desired;
    if (busy) { return; }
    if (!csrfMeta || !csrfMeta.getAttribute('content')) { render(button.getAttribute('aria-pressed') === 'true', true); return; }
    busy = true;
    button.disabled = true;
    desired = button.getAttribute('aria-pressed') !== 'true';
    request('PUT', {desired: desired}, function (error) {
      /* Ignore write response as state authority: always perform independent GET. */
      request('GET', null, function (readError, enabled) {
        busy = false;
        button.disabled = false;
        if (error || readError) { render(button.getAttribute('aria-pressed') === 'true', true); return; }
        render(enabled, false);
      });
    });
  };
  refresh();
  window.setInterval(refresh, 30000);
}());
