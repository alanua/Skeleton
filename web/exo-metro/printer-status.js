/* EXO Metro printer status: ES5, same-origin, read-only, fail-closed. */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) { module.exports = factory(); }
  else { root.ExoMetroPrinterStatus = factory(); }
}(this, function () {
  "use strict";
  var IDS = ["print-status", "print-track", "print-fill", "print-percent",
    "print-remaining", "print-bed", "print-nozzle"];
  var ENDPOINT = "/api/exo/metro/printer/status";
  function nodes(doc) {
    var found = {}, i, node;
    for (i = 0; i < IDS.length; i += 1) {
      node = doc.getElementById(IDS[i]);
      if (!node) { return null; }
      found[IDS[i]] = node;
    }
    return found;
  }
  function finiteNumber(value) {
    return typeof value === "number" && isFinite(value);
  }
  function valid(data) {
    return data && data.schema === "skeleton.exo_metro.octoprint_status.v1" &&
      data.source === "registered_home_edge_octoprint" && data.status === "active" &&
      data.visible === true && (data.active_state === "printing" || data.active_state === "paused") &&
      typeof data.checked_at === "string" && finiteNumber(data.progress_percent) &&
      data.progress_percent >= 0 && data.progress_percent <= 100 &&
      (data.remaining_seconds === null || (finiteNumber(data.remaining_seconds) && data.remaining_seconds >= 0));
  }
  function temperature(value) {
    return finiteNumber(value) ? Math.round(value) + " °C" : "—";
  }
  function remaining(value) {
    var minutes;
    if (!finiteNumber(value)) { return ""; }
    minutes = Math.ceil(value / 60);
    return "Ще " + minutes + " хв";
  }
  function hide(found) {
    if (found) { found["print-status"].setAttribute("hidden", "hidden"); }
    return false;
  }
  function render(doc, data, layoutChanged) {
    var found = nodes(doc), pct;
    if (!found || !valid(data)) { return hide(found); }
    pct = Math.round(data.progress_percent);
    found["print-bed"].textContent = temperature(data.bed_actual_c);
    found["print-nozzle"].textContent = temperature(data.nozzle_actual_c);
    found["print-fill"].style.width = pct + "%";
    found["print-percent"].textContent = pct + "%";
    found["print-remaining"].textContent = remaining(data.remaining_seconds);
    found["print-track"].setAttribute("aria-valuenow", String(pct));
    found["print-status"].removeAttribute("hidden");
    if (typeof layoutChanged === "function") { layoutChanged(); }
    return true;
  }
  function start(rootWindow, doc, layoutChanged) {
    var delay = 15000, stopped = false;
    if (!nodes(doc)) { return { stop: function () {} }; }
    function schedule(ok) {
      delay = ok ? 15000 : Math.min(delay * 2, 120000);
      if (!stopped) { rootWindow.setTimeout(load, delay); }
    }
    function load() {
      var xhr = new rootWindow.XMLHttpRequest(), completed = false;
      function finish(ok) {
        if (completed) { return; }
        completed = true;
        if (!ok) { hide(nodes(doc)); }
        schedule(ok);
      }
      xhr.open("GET", ENDPOINT, true);
      xhr.withCredentials = true;
      xhr.timeout = 8000;
      xhr.onreadystatechange = function () {
        var data;
        if (xhr.readyState !== 4) { return; }
        if (xhr.status === 200) {
          try { data = JSON.parse(xhr.responseText); finish(render(doc, data, layoutChanged)); return; }
          catch (ignore) {}
        }
        finish(false);
      };
      xhr.onerror = xhr.ontimeout = function () { finish(false); };
      xhr.send(null);
    }
    hide(nodes(doc));
    load();
    return { stop: function () { stopped = true; } };
  }
  return { endpoint: ENDPOINT, render: render, start: start };
}));
