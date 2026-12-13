(function (root, document) {
  "use strict";
  var model = root.ExoPanelModel;
  var state = model.makeFixture(new Date().getTime());

  function byId(id) { return document.getElementById(id); }
  function text(node, value) { while (node.firstChild) { node.removeChild(node.firstChild); } node.appendChild(document.createTextNode(value)); }
  function make(tag, className, value) { var node = document.createElement(tag); node.className = className || ""; if (typeof value !== "undefined") { text(node, value); } return node; }
  function twoDigit(value) { return value < 10 ? "0" + value : String(value); }

  function renderClock() {
    var now = new Date();
    var dayNames = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    var monthNames = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
    text(byId("clock"), twoDigit(now.getHours()) + ":" + twoDigit(now.getMinutes()));
    text(byId("date"), dayNames[now.getDay()] + ", " + monthNames[now.getMonth()] + " " + now.getDate());
  }

  function renderList(id, items, renderItem) {
    var list = byId(id); var i;
    while (list.firstChild) { list.removeChild(list.firstChild); }
    for (i = 0; i < items.length; i += 1) { list.appendChild(renderItem(items[i])); }
  }

  function renderInformation() {
    text(byId("weather-temp"), state.weather.temperatureC + "°"); text(byId("weather-label"), state.weather.label);
    renderList("calendar-list", state.calendar, function (item) { var li = make("li", "", item.title); li.appendChild(make("span", "item-value", item.time)); return li; });
    renderList("transport-list", state.transport, function (item) { var li = make("li", "", item.line + " · " + item.destination); li.appendChild(make("span", "item-value", item.minutes + " min")); return li; });
    renderList("news-list", state.news, function (item) { var li = make("li", "", item.title); li.appendChild(make("span", "item-value", item.section)); return li; });
  }

  function renderFreshness() {
    var stale = model.isStale(state.observedAt, new Date().getTime()); var label = stale ? "Stale · 10m+" : "Updated recently"; var ids = ["transport-updated", "remote-updated"]; var i; var node;
    for (i = 0; i < ids.length; i += 1) { node = byId(ids[i]); text(node, label); node.className = "tile-status" + (stale ? " stale" : ""); }
  }

  function renderLight() {
    var power = byId("light-power"); var slider = byId("brightness"); var presets = document.querySelectorAll("[data-preset]"); var i;
    power.disabled = !state.light.available; slider.disabled = !state.light.available;
    for (i = 0; i < presets.length; i += 1) { presets[i].disabled = !state.light.available; }
    power.className = "power-button" + (state.light.power ? " is-on" : ""); power.setAttribute("aria-pressed", state.light.power ? "true" : "false");
    text(power, state.light.available ? "Desk light " + (state.light.power ? "on" : "off") : "Desk light unavailable");
    slider.value = state.light.brightness; text(byId("brightness-value"), state.light.brightness + "%");
  }

  function addRemote(container, remote) {
    var row = make("div", "remote-row"); var button = make("button", "", remote.actionLabel); var temperature = remote.temperatureC === null ? "—" : remote.temperatureC + "°C";
    row.appendChild(make("span", "remote-name", remote.label)); row.appendChild(make("span", "remote-state", remote.state)); row.appendChild(make("span", "remote-temp", temperature));
    button.type = "button"; button.disabled = !remote.available; button.title = "Demo only — no device action"; row.appendChild(button); container.appendChild(row);
  }

  function renderRemotes() {
    var container = byId("remote-list"); var rows = state.remotes.slice(0); var i;
    if (state.printer && state.printer.present) { rows.push(state.printer); }
    while (container.firstChild) { container.removeChild(container.firstChild); }
    for (i = 0; i < rows.length; i += 1) { addRemote(container, rows[i]); }
  }

  function bind() {
    var headings = document.querySelectorAll("[data-menu]"); var presets = document.querySelectorAll("[data-preset]"); var i;
    byId("theme-toggle").onclick = function () { var light = byId("panel").className.indexOf("theme-light") === -1; byId("panel").className = "panel " + (light ? "theme-light" : "theme-dark"); this.setAttribute("aria-pressed", light ? "true" : "false"); text(this, light ? "Dark theme" : "Light theme"); };
    byId("widgets-toggle").onclick = function () { var hidden = byId("panel").className.indexOf("widgets-hidden") !== -1; byId("panel").className = byId("panel").className.replace(" widgets-hidden", "") + (hidden ? "" : " widgets-hidden"); this.setAttribute("aria-pressed", hidden ? "true" : "false"); text(this, hidden ? "Widgets" : "Show widgets"); };
    byId("light-power").onclick = function () { state.light = model.setPower(state.light, !state.light.power); renderLight(); };
    byId("brightness").oninput = byId("brightness").onchange = function () { state.light = model.setBrightness(state.light, this.value); renderLight(); };
    for (i = 0; i < headings.length; i += 1) { headings[i].onclick = function () { var menu = byId(this.getAttribute("data-menu")); var collapsed = menu.className.indexOf("is-collapsed") !== -1; menu.className = collapsed ? "expandable-menu" : "expandable-menu is-collapsed"; this.setAttribute("aria-expanded", collapsed ? "true" : "false"); }; }
    for (i = 0; i < presets.length; i += 1) { presets[i].onclick = function () { state.light = model.applyPreset(state.light, this.getAttribute("data-preset")); renderLight(); }; }
  }

  renderClock(); renderInformation(); renderFreshness(); renderLight(); renderRemotes(); bind();
  root.setInterval(renderClock, 30000); root.setInterval(renderFreshness, 60000);
}(this, document));
