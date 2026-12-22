/* Digital typing effect for login / register: the text types itself, line after line, with a blinking cursor. */
(function () {
  "use strict";
  if (!document.body.classList.contains("auth-body")) return;
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var HERO = [
    [".hero .eyebrow", 14], [".hero h1", 26], [".hero-copy > p", 6],
    [".features li:nth-child(1) b", 14], [".features li:nth-child(1) div > span", 5],
    [".features li:nth-child(2) b", 14], [".features li:nth-child(2) div > span", 5],
    [".features li:nth-child(3) b", 14], [".features li:nth-child(3) div > span", 5],
    [".hero-stats > div:nth-child(1) b", 40], [".hero-stats > div:nth-child(2) b", 40], [".hero-stats > div:nth-child(3) b", 40]
  ];
  var FORM = [[".card-head h2", 28], [".card-head p", 10]];
  function mkCursor() { var c = document.createElement("span"); c.className = "tcur"; c.setAttribute("aria-hidden", "true"); return c; }

  function textNodes(el) {
    var out = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
    while (w.nextNode()) if (w.currentNode.nodeValue.trim()) out.push(w.currentNode);
    return out;
  }
  function prep(el) {
    var nodes = textNodes(el).map(function (n) { var t = n.nodeValue; n.nodeValue = ""; return { n: n, t: t }; });
    el.style.visibility = "visible"; return nodes;
  }
  function type(el, nodes, speed, cursor) {
    return new Promise(function (done) {
      var i = 0, j = 0;
      (function step() {
        if (i >= nodes.length) return done();
        var cur = nodes[i];
        if (j === 0) cur.n.parentNode.insertBefore(cursor, cur.n.nextSibling);
        j += (cur.t.length > 40 ? 2 : 1);
        cur.n.nodeValue = cur.t.slice(0, j);
        cur.n.parentNode.insertBefore(cursor, cur.n.nextSibling);
        if (j >= cur.t.length) { i++; j = 0; }
        setTimeout(step, speed + Math.random() * speed * .6);
      })();
    });
  }

  function run(list, delay) {
    var items = [];
    list.forEach(function (s) { var el = document.querySelector(s[0]); if (el) items.push({ el: el, speed: s[1] }); });
    items.forEach(function (it) { it.el.style.visibility = "hidden"; });
    var cursor = mkCursor(), chain = new Promise(function (r) { setTimeout(r, delay); }), shown = {};
    items.forEach(function (it) {
      chain = chain.then(function () {
        var li = it.el.closest && it.el.closest("li");
        if (li && !li.dataset.t) { li.classList.remove("t-wait"); li.dataset.t = "1"; }
        return type(it.el, prep(it.el), it.speed, cursor).then(function () { return new Promise(function (r) { setTimeout(r, 60); }); });
      });
    });
    return chain.then(function () { return { cursor: cursor, last: items.length ? items[items.length - 1].el : null }; });
  }
  if (reduce) return;
  document.querySelectorAll(".features li").forEach(function (li) { li.classList.add("t-wait"); });
  document.documentElement.classList.add("typing");
  run(HERO, 150).then(function (r) { if (r.last && r.cursor.parentNode) r.last.appendChild(r.cursor); });
  run(FORM, 250).then(function (r) {
    var first = document.querySelector(".auth-form input:not([type=hidden])"); if (first && !first.value) first.focus({ preventScroll: true });
  });
})();
