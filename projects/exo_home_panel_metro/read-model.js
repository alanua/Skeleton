/* Shared EXO Home Panel read model. Fixture and live adapter inputs use this shape. */
(function (root) {
  "use strict";
  var STALE_AFTER_MS = 10 * 60 * 1000;

  function makeFixture(now) {
    var observed = now - (3 * 60 * 1000);
    return {
      schemaVersion: 1, source: "synthetic-fixture", synthetic: true,
      weather: { observedAt: observed, label: "Ясно", temperatureC: 19 },
      calendar: { observedAt: observed, items: [{ time: "09:30", title: "Огляд проєкту" }, { time: "13:00", title: "Обід" }] },
      transport: { observedAt: observed, items: [{ line: "M2", destination: "Центр", minutes: 4 }, { line: "M7", destination: "Набережна", minutes: 11 }] },
      news: { observedAt: observed, items: [{ title: "У районі відкрився сезонний сад", section: "Місцеве" }, { title: "Оновлено вечірній розклад", section: "Місто" }] },
      lights: { observedAt: observed, available: true, items: [
        { id: "kitchen", label: "Кухня", power: false, brightness: 70 },
        { id: "living", label: "Вітальня", power: true, brightness: 45 },
        { id: "bedroom", label: "Спальня", power: false, brightness: 20 }
      ] },
      remotes: { observedAt: observed, items: [
        { id: "studio", label: "Студія", available: false, state: "Не налаштовано", temperatureC: null, actionLabel: "Відкрити" },
        { id: "guest", label: "Гостьова", available: false, state: "Не налаштовано", temperatureC: null, actionLabel: "Відкрити" }
      ] },
      printer: { observedAt: observed, present: false, active: false, label: "3D-принтер", available: false, state: "Не налаштовано", temperatureC: null, actionLabel: "Докладно" }
    };
  }

  function ageLabel(observedAt, now) {
    var age = Math.max(0, now - observedAt); var minutes = Math.floor(age / 60000);
    if (age > STALE_AFTER_MS) { return "Застаріло · " + minutes + " хв"; }
    if (minutes < 1) { return "Щойно"; }
    return "Оновлено " + minutes + " хв тому";
  }

  function isStale(observedAt, now) { return now - observedAt > STALE_AFTER_MS; }
  function setLightPower(lights, id, power) { var i; if (!lights.available) { return lights; } for (i = 0; i < lights.items.length; i += 1) { if (lights.items[i].id === id) { lights.items[i].power = !!power; } } return lights; }
  function setAllLights(lights, power) { var i; if (!lights.available) { return lights; } for (i = 0; i < lights.items.length; i += 1) { lights.items[i].power = !!power; } return lights; }

  root.ExoPanelModel = { STALE_AFTER_MS: STALE_AFTER_MS, makeFixture: makeFixture, ageLabel: ageLabel, isStale: isStale, setLightPower: setLightPower, setAllLights: setAllLights };
}(this));
