'use strict';
var assert = require('node:assert');
var fs = require('node:fs');
var path = require('node:path');
var playwright = require('playwright');
var output = process.argv[2];
var sizes = [[360, 640], [390, 844], [430, 932], [768, 1024], [1024, 768], [1440, 900]];
var html = fs.readFileSync('tests/fixtures/exo_panel_stable/panel.html', 'utf8');
var css = fs.readFileSync('web/exo-stable-v1/exo-stable-v1.css', 'utf8');

function closeEnough(before, after) {
  return ['x', 'y', 'width', 'height'].every(function (key) { return Math.abs(before[key] - after[key]) <= 1; });
}
function overlaps(a, b) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}

(async function () {
  var browser = await playwright.chromium.launch({ headless: true });
  try {
    for (var s = 0; s < sizes.length; s += 1) {
      for (var t = 0; t < 2; t += 1) {
        var page = await browser.newPage({ viewport: { width: sizes[s][0], height: sizes[s][1] } });
        await page.setContent(html);
        await page.addStyleTag({ content: css });
        await page.evaluate(function (dark) {
          var screen = document.getElementById('screen');
          screen.setAttribute('data-theme', dark ? 'dark' : 'light');
          window.__roots = Array.prototype.slice.call(document.querySelectorAll('[data-exo-widget]'));
        }, t === 1);
        var before = await page.locator('.exo-card').evaluateAll(function (nodes) { return nodes.map(function (node) { var r = node.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }); });
        await page.evaluate(function () {
          for (var tick = 0; tick < 31; tick += 1) {
            document.getElementById('weather-current').textContent = tick % 2 ? '-12 °C' : '-11 °C';
            document.getElementById('calendar-freshness').textContent = tick === 15 ? 'Offline' : 'Online';
            document.getElementById('transit-freshness').textContent = tick === 15 ? 'Offline' : 'Online';
            document.getElementById('news-freshness').textContent = tick === 15 ? 'Offline' : 'Online';
          }
          var slider = document.querySelector('[data-light="1"] .exo-range');
          slider.value = '73'; slider.dispatchEvent(new Event('input', { bubbles: true }));
          document.querySelector('[data-light="1"] .exo-percent').textContent = '73%';
          var menu = document.querySelector('[data-light="1"] .exo-menu');
          menu.hidden = false; menu.hidden = true;
        });
        var result = await page.evaluate(function () {
          function rects(selector) { return Array.prototype.map.call(document.querySelectorAll(selector), function (node) { var r = node.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; }); }
          return { hourly: rects('.exo-hourly-cell'), metrics: rects('.exo-metric'), rootsSame: window.__roots.every(function (node) { return document.documentElement.contains(node); }), overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth, scale: getComputedStyle(document.getElementById('screen')).transform, slider: document.querySelector('[data-light="1"] .exo-range').value };
        });
        var after = await page.locator('.exo-card').evaluateAll(function (nodes) { return nodes.map(function (node) { var r = node.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }); });
        before.forEach(function (box, index) { assert.ok(closeEnough(box, after[index]), 'card geometry shifted at ' + sizes[s].join('x')); });
        [result.hourly, result.metrics].forEach(function (boxes) { for (var i = 0; i < boxes.length; i += 1) { for (var j = i + 1; j < boxes.length; j += 1) { assert.ok(!overlaps(boxes[i], boxes[j]), 'weather cells overlap'); } } });
        assert.ok(result.overflow <= 1, 'horizontal overflow at ' + sizes[s].join('x'));
        assert.strictEqual(result.rootsSame, true); assert.ok(result.scale === 'none' || result.scale === 'matrix(1, 0, 0, 1, 0, 0)'); assert.strictEqual(result.slider, '73');
        await page.screenshot({ path: path.join(output, sizes[s].join('x') + '-' + (t ? 'dark' : 'light') + '.png'), fullPage: true });
        await page.close();
      }
    }
  } finally { await browser.close(); }
  console.log('browser geometry and synthetic screenshots OK');
}()).catch(function (error) { console.error(error.stack || error); process.exit(1); });
