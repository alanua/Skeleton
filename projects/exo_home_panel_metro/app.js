(function (root, document) {
  "use strict";
  var state = null, dragging = false, pending = false;
  function byId(id) { return document.getElementById(id); }
  function text(id, value) { var node = byId(id); while (node.firstChild) { node.removeChild(node.firstChild); } node.appendChild(document.createTextNode(value)); }
  function pad(value) { return value < 10 ? "0" + value : String(value); }
  function formatTime(value) { var seconds = Math.max(0, Math.round(value)); var hours = Math.floor(seconds / 3600); var minutes = Math.floor((seconds % 3600) / 60); seconds = seconds % 60; return hours ? hours + ":" + pad(minutes) + ":" + pad(seconds) : minutes + ":" + pad(seconds); }
  function requestId() { return "metro-" + new Date().getTime() + "-" + Math.floor(Math.random() * 100000000); }
  function xhr(method, path, body, callback) { var request = new root.XMLHttpRequest(); request.open(method, path, true); request.withCredentials = true; request.timeout = 5000; if (body) { request.setRequestHeader("Content-Type", "application/json"); request.setRequestHeader("X-CSRF-Token", state.csrf); } request.onreadystatechange = function () { if (request.readyState !== 4) { return; } var data = null; try { data = JSON.parse(request.responseText); } catch (ignore) {} callback(request.status, data); }; request.onerror = request.ontimeout = function () { callback(0, null); }; request.send(body ? JSON.stringify(body) : null); }
  function fit() { var scale = Math.min(1, (root.innerWidth - 36) / 768, (root.innerHeight - 36) / 1024); scale = Math.max(.25, scale); byId("frame").style.width = (768 * scale) + "px"; byId("frame").style.height = (1024 * scale) + "px"; byId("screen").style.transform = "scale(" + scale + ")"; byId("screen").style.webkitTransform = "scale(" + scale + ")"; }
  function clock() { var now = new Date(); var days = ["Неділя", "Понеділок", "Вівторок", "Середа", "Четвер", "П’ятниця", "Субота"]; text("clock", pad(now.getHours()) + ":" + pad(now.getMinutes())); text("date", days[now.getDay()]); }
  function setDisabled(disabled) { byId("tv-back").disabled = disabled; byId("tv-playpause").disabled = disabled; byId("tv-forward").disabled = disabled; byId("tv-progress").disabled = disabled || !state || !state.seekable; }
  function render(next) { var progress = byId("tv-progress"); state = next; if (!next || !next.available) { byId("tv-panel").className = "tv-panel unavailable"; text("tv-status", "Немає з’єднання"); text("tv-playpause", "▶"); text("tv-remaining", "--:--"); text("tv-total", "--:--"); progress.value = 0; progress.max = 1; setDisabled(true); return; } byId("tv-panel").className = "tv-panel"; text("tv-status", pending ? "Підтвердження…" : (next.paused ? "Пауза" : "Відтворення")); text("tv-playpause", next.paused ? "▶" : "Ⅱ"); if (!dragging) { progress.max = String(Math.max(1, Math.round(next.duration_seconds || 1))); progress.value = String(Math.round(next.position_seconds || 0)); } text("tv-total", formatTime(next.duration_seconds || 0)); text("tv-remaining", "−" + formatTime(Math.max(0, (next.duration_seconds || 0) - (next.position_seconds || 0)))); setDisabled(pending); }
  function refresh() { xhr("GET", "/api/exo/metro/tv/state", null, function (status, data) { if (status === 200 && data) { render(data); } else { render(null); } }); }
  function operate(action, position) { var body; if (pending || !state || !state.available) { return; } body = {action: action, request_id: requestId(), media_context: state.media_context}; if (action === "seek") { body.position_seconds = position; } pending = true; render(state); xhr("POST", "/api/exo/metro/tv/operations", body, function (status, data) { pending = false; if (status === 200 && data) { render(data); } else { text("tv-status", "Команду не підтверджено"); byId("tv-status").className = "small-status error"; setDisabled(false); refresh(); } }); }
  byId("tv-playpause").onclick = function () { operate("playpause"); };
  byId("tv-back").onclick = function () { operate("back"); };
  byId("tv-forward").onclick = function () { operate("forward"); };
  byId("tv-progress").onmousedown = byId("tv-progress").ontouchstart = function () { dragging = true; };
  byId("tv-progress").onchange = function () { var value = Number(this.value); dragging = false; if (isFinite(value)) { operate("seek", value); } };
  byId("tv-progress").onmouseup = byId("tv-progress").ontouchend = function () { dragging = false; };
  root.addEventListener("resize", fit); fit(); clock(); refresh(); root.setInterval(clock, 30000); root.setInterval(refresh, 10000);
}(this, document));
