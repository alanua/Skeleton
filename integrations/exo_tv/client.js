/* Existing DOM only. Flat private binding contract is documented in RUNBOOK.md. */
(() => {
  'use strict';
  const ids = ['play', 'back', 'forward', 'seek', 'time', 'status'];
  const elements = Object.fromEntries(ids.map(x => [x, document.getElementById('exo-tv-' + x)]));
  if (Object.values(elements).some(x => !x)) return;
  const status = elements.status;
  Object.assign(status.style, {whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
    height: '1.5em', minHeight: '1.5em', maxHeight: '1.5em', lineHeight: '1.5em'});
  let state = null, received = -Infinity, busy = false;
  const fresh = () => state && Number.isFinite(state.checked_at) && Number.isFinite(state.observed_at)
    && state.checked_at >= state.observed_at && state.checked_at - state.observed_at <= 5
    && performance.now() - received >= 0 && performance.now() - received <= 5000;
  function controls() {
    for (const key of ['play', 'back', 'forward', 'seek']) elements[key].disabled = busy || !fresh()
      || !state.available || state.mode === 'youtube' || (key === 'seek' && !state.can_seek);
  }
  async function refresh() {
    try {
      const response = await fetch('/api/exo/metro/tv/state', {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok) throw Error();
      const next = await response.json();
      state = next; received = performance.now();
      status.textContent = String(next.title || 'Unavailable').replace(/[\r\n\u2028\u2029]+/g, ' ');
      elements.time.textContent = typeof next.time === 'string' ? next.time.replace(/[\r\n]+/g, ' ') : '';
      elements.play.textContent = next.paused ? 'Play' : 'Pause';
    } catch (_) { state = null; status.textContent = 'Unavailable'; }
    controls();
  }
  async function act(action) {
    controls();
    if (busy || !fresh() || !state.available || state.mode === 'youtube' || (action === 'seek' && !state.can_seek)) return;
    const body = {action, media_context: state.media_context, request_id: crypto.randomUUID()};
    if (action === 'seek') {
      body.position_seconds = Number(elements.seek.value);
      if (!Number.isFinite(body.position_seconds) || body.position_seconds < 0) return;
    }
    busy = true; controls();
    try {
      await fetch('/api/exo/metro/tv/operations', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-EXO-CSRF': state.csrf}, body: JSON.stringify(body)});
    } catch (_) { /* uncertain: refresh only, never resend */ }
    finally { state = null; await refresh(); busy = false; controls(); }
  }
  elements.play.addEventListener('click', () => act('playpause'));
  elements.back.addEventListener('click', () => act('back'));
  elements.forward.addEventListener('click', () => act('forward'));
  elements.seek.addEventListener('change', () => act('seek'));
  setInterval(controls, 250);
  // Serialize polls with actions so an old poll cannot overwrite new context.
  async function poll() { if (!busy) { busy = true; await refresh(); busy = false; controls(); } setTimeout(poll, 2000); }
  poll();
})();
