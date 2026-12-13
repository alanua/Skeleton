/* EXO Home Panel read model v1. Synthetic fixture; no I/O or device actions. */
(function (root) {
  "use strict";

  var STALE_AFTER_MS = 10 * 60 * 1000;

  function isStale(observedAt, now) {
    return now - observedAt > STALE_AFTER_MS;
  }

  function makeFixture(now) {
    return {
      schemaVersion: 1,
      source: "synthetic-demo",
      observedAt: now - (3 * 60 * 1000),
      weather: { label: "Clear", temperatureC: 19 },
      calendar: [
        { time: "09:30", title: "Design review" },
        { time: "13:00", title: "Lunch" },
        { time: "16:15", title: "Project check-in" }
      ],
      transport: [
        { line: "M2", destination: "Central", minutes: 4 },
        { line: "M7", destination: "Riverside", minutes: 11 }
      ],
      news: [
        { title: "Neighbourhood garden opens for the season", section: "Local" },
        { title: "Evening transit timetable updated", section: "City" }
      ],
      light: { available: true, power: false, brightness: 0 },
      remotes: [
        { id: "studio", label: "Studio", available: true, state: "Ready", temperatureC: 21.5, actionLabel: "Open" },
        { id: "guest", label: "Guest room", available: false, state: "Unavailable", temperatureC: null, actionLabel: "Open" }
      ],
      printer: { present: true, label: "3D printer", available: true, state: "Idle", temperatureC: 24, actionLabel: "Details" }
    };
  }

  function applyPreset(light, presetName) {
    var presets = { focus: 90, soft: 45, night: 15 };
    if (!light.available || typeof presets[presetName] === "undefined") { return light; }
    return { available: light.available, power: true, brightness: presets[presetName] };
  }

  function setPower(light, power) {
    if (!light.available) { return light; }
    return { available: light.available, power: power, brightness: light.brightness };
  }

  function setBrightness(light, brightness) {
    var value;
    if (!light.available) { return light; }
    value = Math.max(0, Math.min(100, parseInt(brightness, 10) || 0));
    return { available: light.available, power: light.power, brightness: value };
  }

  root.ExoPanelModel = {
    STALE_AFTER_MS: STALE_AFTER_MS,
    isStale: isStale,
    makeFixture: makeFixture,
    applyPreset: applyPreset,
    setPower: setPower,
    setBrightness: setBrightness
  };
}(this));
