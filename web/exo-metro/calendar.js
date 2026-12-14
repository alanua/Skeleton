(function () {
  "use strict";
  var offset = 0;
  var startX = null;
  var list = document.getElementById("events");
  var status = document.getElementById("status");
  var title = document.getElementById("day-title");

  function text(tag, className, value) {
    var node = document.createElement(tag);
    node.className = className;
    node.appendChild(document.createTextNode(value));
    return node;
  }
  function localTime(value) {
    var match = /T(\d\d):(\d\d)/.exec(value);
    return match ? match[1] + ":" + match[2] : value;
  }
  function showMessage(message) {
    while (list.firstChild) { list.removeChild(list.firstChild); }
    list.appendChild(text("li", "message", message));
  }
  function render(data) {
    var i, event, item, range;
    title.firstChild.nodeValue = offset === 0 ? "Heute" : (offset === 1 ? "Morgen" : data.day);
    if (!data.configured) { status.firstChild.nodeValue = "Nicht eingerichtet"; showMessage("Kein Kalender ausgewählt."); return; }
    if (!data.available) { status.firstChild.nodeValue = "Nicht erreichbar"; showMessage("Kalender vorübergehend nicht erreichbar."); return; }
    status.firstChild.nodeValue = data.stale ? "Letzter Stand" : data.timezone;
    while (list.firstChild) { list.removeChild(list.firstChild); }
    if (!data.events.length) { showMessage("Keine Termine."); return; }
    for (i = 0; i < data.events.length; i += 1) {
      event = data.events[i];
      item = document.createElement("li");
      item.className = event.color;
      range = event.all_day ? "Ganztägig" : localTime(event.start) + "–" + localTime(event.end);
      item.appendChild(text("span", "time", range));
      item.appendChild(text("span", "title", event.title));
      list.appendChild(item);
    }
  }
  function load() {
    var xhr = new XMLHttpRequest();
    status.firstChild.nodeValue = "Wird geladen …";
    xhr.open("GET", "/api/exo/metro/calendar?day=" + offset, true);
    xhr.withCredentials = true;
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) { return; }
      if (xhr.status === 200) {
        try { render(JSON.parse(xhr.responseText)); } catch (ignore) { showMessage("Ungültige Antwort."); }
      } else if (xhr.status === 401) { showMessage("Gerät nicht angemeldet."); }
      else { showMessage("Kalender vorübergehend nicht erreichbar."); }
    };
    xhr.send(null);
  }
  function move(change) { var next = offset + change; if (next >= 0 && next < 5) { offset = next; load(); } }
  document.getElementById("previous").onclick = function () { move(-1); };
  document.getElementById("next").onclick = function () { move(1); };
  document.ontouchstart = function (event) { startX = event.touches[0].clientX; };
  document.ontouchend = function (event) {
    var distance;
    if (startX === null || !event.changedTouches.length) { return; }
    distance = event.changedTouches[0].clientX - startX;
    if (distance > 60) { move(-1); } else if (distance < -60) { move(1); }
    startX = null;
  };
  load();
}());
