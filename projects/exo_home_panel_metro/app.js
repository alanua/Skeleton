(function (root, document) {
  "use strict";
  var ICONS = {
    clear: '<circle cx="50" cy="40" r="22" fill="#ffdb91"></circle><path d="M50 4v12M50 64v12M14 40h12M74 40h12M25 15l9 9M66 56l9 9M75 15l-9 9M34 56l-9 9" stroke="#ffdb91" stroke-width="5" stroke-linecap="round"></path>',
    cloudy: '<path d="M18 61a18 18 0 0 1 2-36 27 27 0 0 1 51 9 15 15 0 0 1-3 30H18z" fill="#d5d9ef"></path>',
    rain: '<path d="M18 52a18 18 0 0 1 2-36 27 27 0 0 1 51 9 15 15 0 0 1-3 30H18z" fill="#d5d9ef"></path><path d="M28 64l-7 12M50 64l-7 12M72 64l-7 12" stroke="#b3d4ff" stroke-width="5"></path>',
    snow: '<path d="M18 49a18 18 0 0 1 2-36 27 27 0 0 1 51 9 15 15 0 0 1-3 30H18z" fill="#d5d9ef"></path><text x="24" y="78" fill="#d8ecff" font-size="25">✣ ✣ ✣</text>',
    storm: '<path d="M22 51a17 17 0 0 1-3-34 25 25 0 0 1 46-5 20 20 0 0 1 11 39z" fill="#d5d9ef"></path><path d="M48 43 34 64h12l-5 16 24-27H53l8-10" fill="#ffdb91"></path>',
    fog: '<path d="M12 28h76M20 43h65M10 58h76M25 73h55" stroke="#d5d9ef" stroke-width="7"></path>'
  };
  function byId(id) { return document.getElementById(id); }
  function put(id, value) { var node = byId(id); if (node) { node.textContent = value === null || typeof value === "undefined" ? "—" : String(value); } }
  function number(value, suffix) { return typeof value === "number" && isFinite(value) ? Math.round(value) + suffix : "—"; }
  function clock() { var d = new Date(); var days = ["НД", "ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ"]; var months = ["січ.", "лют.", "бер.", "квіт.", "трав.", "черв.", "лип.", "серп.", "вер.", "жовт.", "листоп.", "груд."]; function pad(n) { return n < 10 ? "0" + n : String(n); } put("clock-time", pad(d.getHours()) + ":" + pad(d.getMinutes())); put("clock-date", days[d.getDay()] + ", " + d.getDate() + " " + months[d.getMonth()]); }
  function render(data) { var w = data && data.weather ? data.weather : {}; var icon = byId("weather-icon"); put("weather-temp", number(w.temperature_c, "°")); put("weather-apparent", "Відчувається як " + number(w.apparent_temperature_c, "°")); put("weather-sunrise", w.sunrise_local); put("weather-sunset", w.sunset_local); put("weather-moon", w.moon_phase); put("weather-humidity", number(w.humidity_percent, "%")); put("weather-pop", number(w.precipitation_probability_percent, "%")); put("weather-cloud", (w.condition_label || "—") + " · " + number(w.cloud_cover_percent, "%")); put("weather-wind", number(w.wind_speed_kmh, " км/год")); put("weather-direction", w.wind_direction); put("weather-hourly", w.next_five_hourly && w.next_five_hourly.length ? w.next_five_hourly.join(" · ") : "—"); put("weather-status", (data.stale ? "Застарілі дані · " : "Оновлено · ") + data.provenance); if (icon) { icon.innerHTML = ICONS[w.icon] || ICONS.cloudy; icon.setAttribute("aria-label", w.condition_label || "Погода"); } }
  function unavailable(message) { put("weather-status", message || "Погода недоступна"); }
  function load() { var xhr = new XMLHttpRequest(); xhr.open("GET", "/api/weather", true); xhr.timeout = 9000; xhr.onreadystatechange = function () { if (xhr.readyState !== 4) { return; } if (xhr.status >= 200 && xhr.status < 300) { try { render(JSON.parse(xhr.responseText)); } catch (ignore) { unavailable("Некоректна відповідь погоди"); } } else { unavailable(); } }; xhr.ontimeout = function () { unavailable("Час очікування погоди вичерпано"); }; xhr.onerror = function () { unavailable(); }; xhr.send(null); }
  function fit() { var frame = byId("frame"); var screen = byId("screen"); var scale = Math.min(1, (root.innerWidth - 36) / 768, Math.max(0.25, (root.innerHeight - 88) / 1024)); frame.style.width = (768 * scale) + "px"; frame.style.height = (1024 * scale) + "px"; screen.style.transform = "scale(" + scale + ")"; screen.style.webkitTransform = "scale(" + scale + ")"; }
  clock(); root.setInterval(clock, 1000); root.addEventListener("resize", fit); fit(); load(); root.setInterval(load, 600000);
}(window, document));
