(function () {
  'use strict';
  if (!window.ko || window.ko.version !== '3.5.3') throw new Error('Knockout 3.5.3 local asset required');
  function Light(id, name, value) { this.id = id; this.name = name; this.value = ko.observable(value); this.status = ko.observable(value ? 'On' : 'Off'); this.pending = null; this.queued = null; }
  function ViewModel() {
    var self = this;
    self.temperature = ko.observable('-12 °C'); self.weatherText = ko.observable('Außergewöhnlich dichter gefrierender Nebel mit starkem Nordwestwind'); self.freshness = ko.observable('Updated just now');
    self.hourly = ko.observableArray(['10:00','11:00','12:00','13:00','14:00'].map(function (t, i) { return { time: t, value: (-12 + i) + ' °C' }; }));
    self.metrics = ko.observableArray([{label:'Feels like',value:'-18 °C'},{label:'Humidity',value:'88%'},{label:'Wind',value:'28 Kilometer pro Stunde aus Nordnordwest mit starken Böen'},{label:'Sunrise',value:'08:41'},{label:'Sunset',value:'16:03'}]);
    self.calendar = ko.observable('Dentist — 14:30'); self.transit = ko.observable('U2 · 4 min'); self.news = ko.observable('Synthetic local headline'); self.offline = ko.observable(false); self.error = ko.observable(''); self.sends = []; self.frames = [];
    self.lights = [new Light('light-1','Kitchen',45),new Light('light-2','Living room',60),new Light('light-3','Hall',0),new Light('light-4','Bedroom',20)];
    self.trace = function (light, event) { self.frames.push({ event: event, value: Number(light.value()), pending: !!light.pending, queued: light.queued }); };
    self.dispatch = function (light, value) { var request = { light: light.id, value: value, ordinal: self.sends.length }; light.pending = request; self.sends.push(request); self.trace(light, 'send'); window.dispatchEvent(new CustomEvent('exo-send', { detail: request })); };
    self.release = function (light) { var value = Number(light.value()); if (light.pending) { light.queued = value === light.pending.value ? null : value; self.trace(light, 'queue'); return true; } self.dispatch(light, value); return true; };
    self.readback = function (id, result) { var light = self.lights.filter(function (x) { return x.id === id; })[0]; if (!light || !light.pending) return false; light.pending = null; if (!result.ok) { self.offline(true); self.error(result.error || 'device offline'); } else { self.offline(false); self.error(''); if (light.queued == null) light.value(result.appliedValue); light.status(result.appliedValue ? 'On' : 'Off'); } self.trace(light, result.ok ? 'readback' : 'offline'); if (light.queued != null) { var queued = light.queued; light.queued = null; self.dispatch(light, queued); } return true; };
    self.resolveAllReverse = function () { self.lights.slice().reverse().forEach(function (light) { if (light.pending) self.readback(light.id, { ok: true, appliedValue: light.pending.value }); }); };
    self.syntheticUpdate = function (tick) { self.freshness('Updated ' + tick + ' seconds ago'); self.calendar('Dentist — ' + (14 + tick % 3) + ':30'); self.transit('U2 · ' + (4 + tick % 2) + ' min'); self.news('Synthetic local headline ' + tick); };
  }
  window.exoFixture = new ViewModel(); ko.applyBindings(window.exoFixture, document.getElementById('screen')); window.exoReady = true;
}());
