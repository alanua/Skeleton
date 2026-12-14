(function (root, document) {
  "use strict";
  var ALIASES = ["desk", "tv_backlight", "lava"], LABELS = {desk: "Настільна лампа", tv_backlight: "TV-підсвітка", lava: "Лава-лампа"};
  var MODES = {desk: ["Ніч", "Відпочинок", "Читання", "Робота", "Максимум"], tv_backlight: ["Ambilight", "Теплий", "Кіно", "Білий", "Кольоровий"], lava: ["Лава", "Веселка", "Спокій"]};
  var timers = {}, current = {}, mutationsEnabled = false;
  function byId(id) { return document.getElementById(id); }
  function text(node, value) { if (node) { node.textContent = value; } }
  function device(alias) { var i, list = current.devices || []; for (i = 0; i < list.length; i += 1) { if (list[i].alias === alias) { return list[i]; } } return null; }
  function button(label, className) { var node = document.createElement("button"); node.type = "button"; node.className = className; node.textContent = label; return node; }
  function dispatch(alias, action, value) {
    var xhr;
    if (!mutationsEnabled) { return; }
    xhr = new XMLHttpRequest(); xhr.open("POST", "/api/home/operations", true); xhr.setRequestHeader("Content-Type", "application/json");
    xhr.onreadystatechange = function () { if (xhr.readyState === 4) { load(); } };
    xhr.send(JSON.stringify({alias: alias, action: action, value: value}));
  }
  function debounce(alias, value) { if (timers[alias]) { root.clearTimeout(timers[alias]); } timers[alias] = root.setTimeout(function () { dispatch(alias, "brightness", value); }, 350); }
  function renderLight(alias) {
    var state = device(alias), row = document.createElement("div"), power = button("⏻", "power"), slider = document.createElement("div"), fill = document.createElement("div"), label = document.createElement("div"), pct = document.createElement("span"), input = document.createElement("input"), modes = document.createElement("div"), i, mode;
    row.className = "row light" + (!state || !state.available ? " unavailable" : ""); row.id = "ha-" + alias;
    power.setAttribute("aria-label", "Живлення: " + LABELS[alias]); power.disabled = !mutationsEnabled || !state || !state.available;
    if (state && state.on) { power.className += " on"; } power.setAttribute("aria-pressed", String(!!(state && state.on)));
    power.onclick = function () { dispatch(alias, "power", !(state && state.on)); };
    slider.className = "slider"; fill.className = "fill"; label.className = "label"; pct.className = "pct";
    input.type = "range"; input.min = "1"; input.max = "100"; input.disabled = !mutationsEnabled || !state || !state.available;
    input.value = state && state.brightness !== null ? state.brightness : 1;
    fill.style.width = state && state.on && state.brightness !== null ? state.brightness + "%" : "0%";
    text(pct, !state || !state.available ? "Недоступно" : (state.brightness === null ? "—" : state.brightness + "%"));
    label.appendChild(document.createTextNode(LABELS[alias] + " ")); label.appendChild(pct); input.oninput = function () { fill.style.width = input.value + "%"; text(pct, input.value + "%"); debounce(alias, Number(input.value)); };
    slider.appendChild(fill); slider.appendChild(label); slider.appendChild(input); row.appendChild(power); row.appendChild(slider);
    modes.className = "modes";
    for (i = 0; i < MODES[alias].length; i += 1) { mode = button(MODES[alias][i], "mode"); mode.disabled = !mutationsEnabled || !state || !state.available; mode.onclick = (function (name) { return function () { dispatch(alias, "mode", name); }; }(MODES[alias][i])); modes.appendChild(mode); }
    row.appendChild(modes); return row;
  }
  function render(data) {
    var holder = byId("ha-lights"), i, tv; current = data || {}; mutationsEnabled = data.status === "ok" && !data.stale && data.mutations_enabled === true;
    while (holder.firstChild) { holder.removeChild(holder.firstChild); } for (i = 0; i < ALIASES.length; i += 1) { holder.appendChild(renderLight(ALIASES[i])); }
    text(byId("ha-status"), data.status === "error" ? "Стан недоступний" : (data.stale ? "Застарілий стан · команди вимкнено" : (mutationsEnabled ? "Стан перевірено" : "Лише перегляд · команди очікують схвалення")));
    tv = device("television"); byId("all-lights-off").disabled = !mutationsEnabled; byId("television-off").disabled = !mutationsEnabled || !tv || !tv.available || !tv.on;
  }
  function failed() { render({status: "error", stale: false, mutations_enabled: false, devices: []}); }
  function load() { var xhr = new XMLHttpRequest(); xhr.open("GET", "/api/home/state", true); xhr.timeout = 8000; xhr.onreadystatechange = function () { if (xhr.readyState !== 4) { return; } if (xhr.status >= 200 && xhr.status < 300) { try { render(JSON.parse(xhr.responseText)); } catch (ignore) { failed(); } } else { failed(); } }; xhr.onerror = failed; xhr.ontimeout = failed; xhr.send(null); }
  byId("all-lights-off").onclick = function () { dispatch("desk", "power", false); dispatch("tv_backlight", "power", false); dispatch("lava", "power", false); };
  byId("television-off").onclick = function () { dispatch("television", "power", false); };
  load(); root.setInterval(load, 30000);
}(window, document));
