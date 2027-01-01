(function (root, document) {
  "use strict";
  var endpoint = "/api/exo/metro/course-routine";
  var status = document.getElementById("course-calendar-status");
  var course = document.querySelector('[data-route-key="courses"]');
  var lastPositiveUntil = 0;
  var resolved = false;
  var pending = false;

  function label(state) {
    if (state === "pair_required") { return "Календар: потрібне сполучення"; }
    if (state === "stale") { return "Календар: дані застаріли"; }
    if (state === "unavailable") { return "Календар: недоступний"; }
    if (state === "loading") { return "Календар: оновлення"; }
    return "";
  }
  function render(data) {
    var suppress = data.courseRoutineSuppressed === true;
    resolved = true;
    if (suppress && typeof data.serviceDayEnd === "number") { lastPositiveUntil = data.serviceDayEnd; }
    if (data.calendarState === "course_day") { lastPositiveUntil = 0; }
    if (course) { course.hidden = suppress; course.setAttribute("aria-hidden", suppress ? "true" : "false"); }
    if (status) { status.textContent = label(data.calendarState); status.style.visibility = status.textContent ? "visible" : "hidden"; }
  }
  function failure() {
    var preserve = lastPositiveUntil > new Date().getTime();
    resolved = true;
    if (course) { course.hidden = preserve; course.setAttribute("aria-hidden", preserve ? "true" : "false"); }
    if (status) { status.textContent = "Календар: недоступний"; status.style.visibility = "visible"; }
  }
  function refresh() {
    var xhr;
    if (pending) { return; }
    pending = true;
    xhr = new XMLHttpRequest();
    xhr.open("GET", endpoint, true);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    xhr.onreadystatechange = function () {
      var data;
      if (xhr.readyState !== 4) { return; }
      pending = false;
      if (xhr.status < 200 || xhr.status >= 300) { failure(); return; }
      try { data = JSON.parse(xhr.responseText); } catch (ignore) { failure(); return; }
      if (!data || data.schema !== "exo.metro.course_vacation_gate.v1") { failure(); return; }
      render(data);
    };
    xhr.onerror = xhr.ontimeout = function () { pending = false; failure(); };
    xhr.timeout = 5000;
    xhr.send(null);
  }
  /* The server-rendered route is held only until the first authoritative read,
     preventing a vacation route flash. Later refreshes retain the last frame. */
  if (course && !resolved) { course.hidden = true; course.setAttribute("aria-hidden", "true"); }
  refresh();
  root.setInterval(refresh, 60000);
}(this, document));
