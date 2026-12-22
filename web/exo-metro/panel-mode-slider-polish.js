(function (root) {
  'use strict';
  var MODES = '\u0420\u0435\u0436\u0438\u043c\u0438';
  var ALL = '\u0423\u0441\u0456 \u0440\u0435\u0436\u0438\u043c\u0438';
  var MAIN = '\u041e\u0441\u043d\u043e\u0432\u043d\u0456 \u0440\u0435\u0436\u0438\u043c\u0438';

  function hasClass(node, name) {
    return (' ' + (node.className || '') + ' ').indexOf(' ' + name + ' ') !== -1;
  }
  function setClass(node, name, enabled) {
    var value = (' ' + (node.className || '') + ' ').replace(new RegExp(' ' + name + ' ', 'g'), ' ');
    if (enabled) { value += name + ' '; }
    node.className = value.replace(/^\s+|\s+$/g, '');
  }
  function parentGroup(input) {
    var node = input.parentNode;
    while (node && node !== document.body) {
      if (hasClass(node, 'slider-control') || hasClass(node, 'video-seek') || node.getAttribute('data-slider-group') !== null) { return node; }
      node = node.parentNode;
    }
    return input.parentNode;
  }
  function rangeDisabled(input) {
    return input.disabled === true || input.getAttribute('disabled') !== null || input.getAttribute('aria-disabled') === 'true';
  }
  function decorateSliders(scope) {
    var ranges = (scope || document).querySelectorAll('input[type="range"]'), i, group;
    for (i = 0; i < ranges.length; i += 1) {
      group = parentGroup(ranges[i]);
      if (group) {
        setClass(group, 'exo-slider-group', true);
        setClass(group, 'is-disabled', rangeDisabled(ranges[i]));
      }
    }
  }
  function authoritativeLabel(state) {
    var value, i, presets = [20, 60, 100];
    if (!state || state.fresh !== true || state.available !== true) { return MODES; }
    if (state.kind === 'desk') {
      value = Number(state.brightness);
      for (i = 0; i < presets.length; i += 1) { if (value === presets[i]) { return String(presets[i]) + '%'; } }
      return MODES;
    }
    if (state.kind === 'wled' && typeof state.effect === 'string' && state.effect.replace(/^\s+|\s+$/g, '')) {
      return state.effect;
    }
    return MODES;
  }
  function renderAuthoritative(state) {
    var selector, labels, i, label;
    if (!state || typeof state.deviceId !== 'string' || !state.deviceId) { return false; }
    selector = '[data-mode-label-for="' + state.deviceId.replace(/["\\]/g, '\\$&') + '"]';
    labels = document.querySelectorAll(selector);
    label = authoritativeLabel(state);
    for (i = 0; i < labels.length; i += 1) { labels[i].textContent = label; }
    return labels.length > 0;
  }
  function removeCloseControls(scope) {
    var nodes = (scope || document).querySelectorAll('[data-modes-close], .modes-close, #modes-close'), i;
    for (i = nodes.length - 1; i >= 0; i -= 1) {
      if (nodes[i].parentNode) { nodes[i].parentNode.removeChild(nodes[i]); }
    }
  }
  function finishModeLists(scope) {
    var lists = (scope || document).querySelectorAll('[data-mode-options], .mode-options'), i, buttons, j, finalButton, text;
    for (i = 0; i < lists.length; i += 1) {
      setClass(lists[i], 'exo-mode-options', true);
      buttons = lists[i].querySelectorAll('button');
      finalButton = null;
      for (j = 0; j < buttons.length; j += 1) {
        text = (buttons[j].textContent || '').replace(/^\s+|\s+$/g, '');
        if (text === ALL || text === MAIN) { finalButton = buttons[j]; }
      }
      if (finalButton) {
        setClass(finalButton, 'exo-mode-list-final', true);
        if (finalButton.nextSibling) { lists[i].appendChild(finalButton); }
      }
    }
  }
  function refresh(scope) {
    decorateSliders(scope);
    removeCloseControls(scope);
    finishModeLists(scope);
  }
  function init() {
    var observer;
    refresh(document);
    document.addEventListener('exo:authoritative-light-state', function (event) { renderAuthoritative(event.detail); }, false);
    if (root.MutationObserver) {
      observer = new root.MutationObserver(function () { refresh(document); });
      observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'aria-disabled'] });
    }
  }
  root.ExoPanelPolish = {
    authoritativeLabel: authoritativeLabel,
    decorateSliders: decorateSliders,
    finishModeLists: finishModeLists,
    removeCloseControls: removeCloseControls,
    renderAuthoritative: renderAuthoritative,
    refresh: refresh
  };
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init, false); } else { init(); }
}(this));
