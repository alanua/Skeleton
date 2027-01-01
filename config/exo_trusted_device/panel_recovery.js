(function (root, document) {
  "use strict";
  var busy = false, timer = null, delay = 1000, MAX_DELAY = 30000;
  function meta(name) { var n = document.querySelector('meta[name="' + name + '"]'); return n ? n.getAttribute("content") : ""; }
  function request(method, path, body, done) {
    var xhr = new XMLHttpRequest(), csrf = meta("exo-csrf-token");
    xhr.open(method, path, true); xhr.timeout = 8000; xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    if (method !== "GET") { xhr.setRequestHeader("Content-Type", "application/json"); xhr.setRequestHeader("X-CSRF-Token", csrf); }
    xhr.onreadystatechange = function () { if (xhr.readyState === 4) { done(xhr.status, xhr.responseText); } };
    xhr.onerror = xhr.ontimeout = function () { done(0, ""); };
    xhr.send(body ? JSON.stringify(body) : null);
  }
  function schedule(ms) { if (timer) { root.clearTimeout(timer); } timer = root.setTimeout(tick, ms); }
  function tick() {
    if (busy) { return; } busy = true;
    request("POST", "/api/session/renew", {}, function (status, text) {
      var data = null; try { data = JSON.parse(text || "null"); } catch (ignore) {}
      if (status === 200) { delay = 60000; busy = false; schedule(delay); return; }
      if (status === 409 && data && data.state === "pair_required" && data.challenge) {
        request("POST", "/api/session/trusted-recover", {challenge: data.challenge}, function (recoveryStatus) {
          busy = false;
          if (recoveryStatus === 200) {
            delay = 1000;
            request("GET", "/api/session/readback", null, function (readStatus) {
              if (readStatus === 200) { schedule(delay); } else { schedule(MAX_DELAY); }
            });
          } else {
            /* Missing/invalid HttpOnly grant is terminal: show the server's
             * bounded operator re-enrollment UI; never loop or reload. */
            document.documentElement.setAttribute("data-exo-reenrollment-required", "true");
          }
        });
        return;
      }
      busy = false; delay = Math.min(MAX_DELAY, delay * 2); schedule(delay + Math.floor(Math.random() * 500));
    });
  }
  function activity() { if (!busy && delay > 1000) { delay = 1000; schedule(delay); } }
  document.addEventListener("visibilitychange", activity, false);
  document.addEventListener("touchstart", activity, false);
  root.addEventListener("online", activity, false);
  schedule(delay);
}(window, document));
