(function (root, document) {
  "use strict";
  var ALIASES = ["desk", "tv_backlight", "lava"];
  var LABELS = {desk: "Настільна лампа", tv_backlight: "TV-підсвітка", lava: "Лава-лампа"};
  var timers = {}, current = {devices: []}, busy = {}, errors = {}, sequence = 0;
  function byId(id) { return document.getElementById(id); }
  function setText(node, value) { if (node) { node.textContent = value; } }
  function meta(name) { var node = document.querySelector('meta[name="' + name + '"]'); return node ? node.getAttribute("content") : ""; }
  function device(alias) {
    var i;
    for (i = 0; i < current.devices.length; i += 1) {
      if (current.devices[i].alias === alias) { return current.devices[i]; }
    }
    return null;
  }
  function supports(state, action) { return state && state.available && state.operations.indexOf(action) !== -1; }
  function requestId(alias, action) {
    sequence += 1;
    return "metro-" + alias + "-" + action + "-" + new Date().getTime() + "-" + sequence;
  }
  function load() {
    var xhr = new XMLHttpRequest();
    xhr.open("GET", "/api/exo/metro/ha/state", true);
    xhr.withCredentials = true; xhr.timeout = 8000;
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) { return; }
      if (xhr.status === 200) {
        try { render(JSON.parse(xhr.responseText)); return; } catch (ignore) {}
      }
      render({status: "error", stale: false, devices: []});
    };
    xhr.onerror = xhr.ontimeout = function () { render({status: "error", stale: false, devices: []}); };
    xhr.send(null);
  }
  function dispatch(alias, action, value, done) {
    var state = device(alias), xhr = new XMLHttpRequest();
    if (busy[alias] || !supports(state, action) || current.stale) { if (done) { done(false); } return; }
    busy[alias] = true; render(current);
    xhr.open("POST", "/api/exo/metro/ha/operations", true);
    xhr.withCredentials = true; xhr.timeout = 12000;
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.setRequestHeader("X-CSRF-Token", meta("exo-csrf-token"));
    xhr.onreadystatechange = function () {
      var ok = false, response;
      if (xhr.readyState !== 4) { return; }
      if (xhr.status === 200) {
        try {
          response = JSON.parse(xhr.responseText);
          ok = response.status === "verified";
        } catch (ignore) {}
      }
      busy[alias] = false;
      if (ok) { delete errors[alias]; } else { errors[alias] = "OPERATION_FAILED"; }
      load();
      if (done) { done(ok); }
    };
    xhr.onerror = xhr.ontimeout = function () {
      busy[alias] = false; errors[alias] = "OPERATION_FAILED"; render(current);
      if (done) { done(false); }
    };
    xhr.send(JSON.stringify({alias: alias, action: action, value: value,
      approval: meta("exo-approval-token"), idempotency_key: requestId(alias, action)}));
  }
  function makeButton(label, className) {
    var node = document.createElement("button");
    node.type = "button"; node.className = className; node.textContent = label;
    return node;
  }
  function renderLight(alias) {
    var state = device(alias), row = document.createElement("div");
    var power = makeButton("⏻", "power"), slider = document.createElement("div");
    var fill = document.createElement("div"), label = document.createElement("div");
    var pct = document.createElement("span"), input = document.createElement("input");
    var modes = document.createElement("div"), error = document.createElement("div"), i, mode;
    row.className = "row light" + (!state || !state.available ? " unavailable" : "");
    row.id = "ha-" + alias; power.disabled = busy[alias] || !supports(state, "power") || current.stale;
    power.setAttribute("aria-label", "Живлення: " + LABELS[alias]);
    power.setAttribute("aria-pressed", String(!!(state && state.on)));
    if (state && state.on) { power.className += " on"; }
    power.onclick = function () { dispatch(alias, "power", !state.on); };
    slider.className = "slider"; fill.className = "fill"; label.className = "label"; pct.className = "pct";
    input.type = "range"; input.min = "1"; input.max = "100";
    input.disabled = busy[alias] || !supports(state, "brightness") || current.stale;
    input.value = state && state.brightness !== null ? state.brightness : 1;
    fill.style.width = state && state.on && state.brightness !== null ? state.brightness + "%" : "0%";
    setText(pct, !state || !state.available ? "Недоступно" : (state.brightness === null ? "—" : state.brightness + "%"));
    label.appendChild(document.createTextNode(LABELS[alias] + " ")); label.appendChild(pct);
    input.onchange = function () { dispatch(alias, "brightness", Number(input.value)); };
    input.oninput = function () {
      if (timers[alias]) { root.clearTimeout(timers[alias]); }
      timers[alias] = root.setTimeout(function () { input.onchange(); }, 400);
    };
    slider.appendChild(fill); slider.appendChild(label); slider.appendChild(input);
    row.appendChild(power); row.appendChild(slider); modes.className = "modes";
    if (state && supports(state, "mode")) {
      for (i = 0; i < state.modes.length; i += 1) {
        mode = makeButton(state.modes[i], "mode"); mode.disabled = !!busy[alias];
        mode.onclick = (function (name) { return function () { dispatch(alias, "mode", name); }; }(state.modes[i]));
        modes.appendChild(mode);
      }
    }
    error.className = "device-error";
    if (errors[alias]) { setText(error, "Команду не підтверджено"); }
    else if (state && state.error) { setText(error, state.error === "BINDING_UNRESOLVED" ? "Не прив’язано" : "Помилка пристрою"); }
    row.appendChild(modes); row.appendChild(error); return row;
  }
  function render(data) {
    var holder = byId("ha-lights"), tv, i;
    current = data || {devices: []}; current.devices = current.devices || [];
    while (holder.firstChild) { holder.removeChild(holder.firstChild); }
    for (i = 0; i < ALIASES.length; i += 1) { holder.appendChild(renderLight(ALIASES[i])); }
    setText(byId("ha-status"), current.status === "error" ? "Стан недоступний" :
      (current.stale ? "Застарілий стан · команди вимкнено" : "Стан Home Assistant"));
    tv = device("television");
    byId("all-lights-off").disabled = current.stale || ALIASES.some(function (alias) { return !supports(device(alias), "power"); });
    byId("television-off").disabled = current.stale || !supports(tv, "power") || !tv.on || busy.television;
  }
  function powerOffSerial(index) {
    var state;
    if (index >= ALIASES.length) { return; }
    state = device(ALIASES[index]);
    if (!state || !state.on) { powerOffSerial(index + 1); return; }
    dispatch(ALIASES[index], "power", false, function (ok) { if (ok) { powerOffSerial(index + 1); } });
  }
  byId("all-lights-off").onclick = function () { powerOffSerial(0); };
  byId("television-off").onclick = function () { dispatch("television", "power", false); };
  load(); root.setInterval(load, 30000);
}(window, document));
