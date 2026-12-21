(function () {
  'use strict';
  var sends = [], frames = [], controls = [];
  document.getElementById('weather-summary').textContent = 'Außergewöhnlich dichter gefrierender Nebel mit starkem Nordwestwind';
  document.querySelectorAll('.exo-metric-value')[2].textContent = '28 Kilometer pro Stunde aus Nordnordwest mit starken Böen';
  Array.prototype.forEach.call(document.querySelectorAll('[data-light]'), function (row, index) {
    var slider = row.querySelector('.exo-range'), percent = row.querySelector('.exo-percent');
    var widget = new ExoStableState.Widget({ root: row, initial: { value: Number(slider.value), pending: false, error: '' }, render: function (state, h) { slider.value = state.value; h.text(percent, state.value + '%'); frames.push({ device: index, value: state.value, pending: state.pending, error: state.error }); } });
    function send(value, token) { sends.push({ device: index, value: value, token: token, widget: widget }); window.dispatchEvent(new CustomEvent('exo-send', { detail: { device: index, value: value } })); }
    slider.addEventListener('input', function () { widget.preview(Number(slider.value)); });
    slider.addEventListener('change', function () { widget.commit(send); });
    controls.push({ slider: slider, widget: widget });
  });
  window.exoFixture = {
    sends: sends, frames: frames, slider: controls[0].slider, controls: controls,
    resolveAt: function (index, result) { var request = sends[index]; return request.widget.resolve(request.token, result); },
    resolveAllReverse: function () { sends.filter(function (r) { return r.widget.pending === r.token; }).reverse().forEach(function (r) { r.widget.resolve(r.token, { ok: true, appliedValue: r.value, sequence: 20 + r.device }); }); },
    syntheticUpdate: function (tick) { document.getElementById('weather-freshness').textContent = 'Updated ' + tick + ' seconds ago'; document.getElementById('calendar-items').textContent = 'Dentist — ' + (14 + tick % 3) + ':30'; document.getElementById('transit-items').textContent = 'U2 · ' + (4 + tick % 2) + ' min'; document.getElementById('news-items').textContent = 'Synthetic headline ' + tick; }
  };
  window.exoReady = true;
}());
