// Run directly with node: synthetic DOM, fetch and monotonic clock only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('integrations/exo_tv/client.js', 'utf8');
const elements = {};
for (const key of ['play', 'back', 'forward', 'seek', 'time', 'status']) {
  elements['exo-tv-' + key] = {style: {}, value: '12', events: {}, textContent: '',
    addEventListener(name, fn) { this.events[name] = fn; }};
}
let now = 100, posts = [], timers = [], interval;
let data = {title: 'Private\nTitle\u2028one line', mode: 'music', available: true, paused: true,
  can_seek: true, observed_at: 1000, checked_at: 1001, media_context: 'opaque', csrf: 'csrf'};
const sandbox = {document: {getElementById: id => elements[id]}, performance: {now: () => now},
  crypto: {randomUUID: () => 'synthetic_request_001'},
  setInterval: fn => {interval = fn;}, setTimeout: fn => timers.push(fn),
  fetch: async (url, opts) => {
    if (opts.method === 'POST') { posts.push({url, opts}); throw Error('uncertain'); }
    return {ok: true, json: async () => ({...data})};
  }};
const flush = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  vm.runInNewContext(source, sandbox); await flush();
  const play = elements['exo-tv-play'], status = elements['exo-tv-status'];
  assert.equal(status.textContent, 'Private Title one line');
  assert.equal(status.style.whiteSpace, 'nowrap'); assert.equal(status.style.overflow, 'hidden');
  assert.equal(status.style.textOverflow, 'ellipsis'); assert.equal(status.style.height, '1.5em');
  assert.equal(play.disabled, false); assert.equal(play.textContent, 'Play');
  now += 6000; interval(); assert.equal(play.disabled, true);
  await play.events.click(); assert.equal(posts.length, 0);
  now = 200; data.mode = 'tv'; data.paused = false;
  timers.shift()(); await flush(); assert.equal(play.textContent, 'Pause');
  await play.events.click(); await flush(); assert.equal(posts.length, 1);
  assert.equal(posts[0].opts.headers['X-EXO-CSRF'], 'csrf');
  assert.equal(JSON.parse(posts[0].opts.body).action, 'playpause');
  assert.equal(play.textContent, 'Pause'); // no optimistic toggle, no retry after uncertain
  data.mode = 'youtube'; timers.shift()(); await flush(); assert.equal(play.disabled, true);
  await play.events.click(); assert.equal(posts.length, 1);
  data.mode = 'music'; data.checked_at = 1100;
  timers.shift()(); await flush(); assert.equal(play.disabled, true);
  data.checked_at = 999; timers.shift()(); await flush(); assert.equal(play.disabled, true);
  assert(!source.includes('Date.now')); assert(!source.includes('innerHTML'));
  console.log('exo TV client synthetic checks passed');
})().catch(err => {console.error(err); process.exitCode = 1;});
