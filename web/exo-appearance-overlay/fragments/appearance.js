<script>
(function () {
  'use strict';
  var STYLE_KEY = 'exo.panel.style.v1';
  var THEME_KEY = 'exo.panel.theme.v1';
  var root = document.getElementById('screen');
  function read(key, fallback) { try { var value = window.localStorage.getItem(key); return value === null ? fallback : value; } catch (ignore) { return fallback; } }
  function write(key, value) { try { window.localStorage.setItem(key, value); } catch (ignore) {} }
  function hasClass(name) { return (' ' + root.className + ' ').indexOf(' ' + name + ' ') !== -1; }
  function setClass(name, on) { var value = (' ' + root.className + ' ').replace(new RegExp(' ' + name + ' ', 'g'), ' '); root.className = (value + (on ? name : '')).replace(/^\s+|\s+$/g, ''); }
  function applyStyle(value) {
    var style = value === 'glass' ? 'glass' : 'metro', buttons = document.querySelectorAll('[data-exo-style]'), i;
    setClass('exo-glass', style === 'glass');
    for (i = 0; i < buttons.length; i += 1) { buttons[i].setAttribute('aria-pressed', String(buttons[i].getAttribute('data-exo-style') === style)); }
    write(STYLE_KEY, style);
  }
  function restoreTheme() { var value = read(THEME_KEY, hasClass('dark') ? 'dark' : 'light'); setClass('dark', value === 'dark'); }
  window.ExoAppearance = { saveTheme: function (dark) { write(THEME_KEY, dark ? 'dark' : 'light'); } };
  restoreTheme();
  applyStyle(read(STYLE_KEY, 'metro'));
  document.addEventListener('click', function (event) { var node = event.target; if (node && node.getAttribute && node.getAttribute('data-exo-style')) { applyStyle(node.getAttribute('data-exo-style')); } }, false);
}());
</script>
