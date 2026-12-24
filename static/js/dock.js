/* Floating chat dock: launcher, conversation list and up to 2 mini chat windows on every page. */
(function () {
  var dock = document.getElementById("chat-dock");
  if (!dock) return;
  if (/^\/messages\//.test(location.pathname)) { dock.hidden = true; return; } // the full chat page has its own UI
  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || dock.dataset.csrf;
  var panel = document.getElementById("dk-panel"), list = document.getElementById("dk-list"), wins = document.getElementById("dk-wins");
  var launch = document.getElementById("dk-launch"), countEl = document.getElementById("dk-count"), filter = document.getElementById("dk-filter");
  var MAX = window.innerWidth < 720 ? 1 : 2, KEY = "pn_dock_v1", open = {};
  var T = function (k) { return dock.dataset[k] || ""; };

  function save() {
    try { sessionStorage.setItem(KEY, JSON.stringify({ panel: !panel.hidden, wins: Object.keys(open).map(Number) })); } catch (e) {}
  }
  function setCount(n) { countEl.hidden = !n; countEl.textContent = n > 99 ? "99+" : n; launch.classList.toggle("has-unread", !!n); }
  function get(url) { return fetch(url, { credentials: "same-origin" }).then(function (r) { if (!r.ok) throw r; return r.json(); }); }
  function threadUrl(id) { return dock.dataset.threadUrl.replace(/0\/$/, id + "/"); }

  // ---------- conversation list
  function loadList() {
    get(dock.dataset.listUrl).then(function (d) {
      list.innerHTML = d.html; setCount(d.unread); applyFilter();
    }).catch(function () {});
  }
  function applyFilter() {
    var q = (filter.value || "").trim().toLowerCase();
    list.querySelectorAll(".dk-item").forEach(function (b) { b.hidden = q && b.dataset.name.indexOf(q) === -1; });
  }
  filter.addEventListener("input", applyFilter);
  list.addEventListener("click", function (e) {
    var b = e.target.closest(".dk-item"); if (!b) return;
    openWin(parseInt(b.dataset.uid, 10));
    if (window.innerWidth < 720) togglePanel(false);
  });
  function togglePanel(on) {
    panel.hidden = on === undefined ? !panel.hidden : !on;
    launch.classList.toggle("active", !panel.hidden); dock.classList.toggle("panel-open", !panel.hidden);
    if (!panel.hidden) { loadList(); filter.value = ""; }
    save();
  }
  launch.addEventListener("click", function () { togglePanel(); });
  document.getElementById("dk-close").addEventListener("click", function () { togglePanel(false); });

  // ---------- mini windows
  function openWin(uid) {
    if (open[uid]) { open[uid].el.classList.remove("min"); open[uid].input && open[uid].input.focus(); return; }
    var ids = Object.keys(open);
    if (ids.length >= MAX) closeWin(parseInt(ids[0], 10));
    var el = document.createElement("div"); el.className = "dk-win"; el.innerHTML =
      '<div class="dk-whead"><a class="dk-av"></a><span class="dk-wtitle"><b></b><small class="muted"></small></span>' +
      '<a class="dk-ic dk-full" target="_self"></a><button type="button" class="dk-ic dk-min" aria-label="Minimise">&minus;</button><button type="button" class="dk-ic dk-x" aria-label="Close">&times;</button></div>' +
      '<div class="dk-wbody"><div class="msg-list"></div></div>' +
      '<div class="dk-wnote" hidden></div>' +
      '<form class="dk-form"><label class="dk-attach" title="Attach"><svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11.5 12.2 19.3a5 5 0 0 1-7-7l8.4-8.4a3.3 3.3 0 0 1 4.7 4.7l-8.4 8.4a1.7 1.7 0 0 1-2.4-2.4l7.7-7.7"/></svg><input type="file" hidden accept="image/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.rtf,.odt"></label><textarea rows="1" maxlength="2000"></textarea><button class="dk-send" type="submit" aria-label="Send"><svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12 20 4l-4 16-4-7z"/></svg></button></form>';
    wins.appendChild(el);
    var w = open[uid] = { uid: uid, el: el, last: 0, busy: false, timer: null, body: el.querySelector(".dk-wbody"), list: el.querySelector(".msg-list"), input: el.querySelector("textarea"), file: el.querySelector(".dk-form input[type=file]"), attach: el.querySelector(".dk-attach"), form: el.querySelector("form"), note: el.querySelector(".dk-wnote") };
    el.querySelector(".dk-min").onclick = function () { el.classList.toggle("min"); };
    el.querySelector(".dk-whead").addEventListener("click", function (e) { if (e.target.closest(".dk-ic,a")) return; el.classList.toggle("min"); });
    el.querySelector(".dk-x").onclick = function () { closeWin(uid); };
    get(threadUrl(uid)).then(function (d) { fill(w, d); }).catch(function () { closeWin(uid); });
    save();
  }
  function closeWin(uid) {
    var w = open[uid]; if (!w) return;
    clearInterval(w.timer); w.el.classList.add("closing");
    setTimeout(function () { w.el.remove(); }, 180); delete open[uid]; save();
  }
  function toBottom(w) { w.body.scrollTop = w.body.scrollHeight; }
  function append(w, html) {
    if (!html) return;
    var t = document.createElement("div"); t.innerHTML = html;
    var seps = w.list.querySelectorAll(".day-sep"), lastSep = seps.length ? seps[seps.length - 1].textContent : null;
    var first = t.firstElementChild;
    if (first && first.classList.contains("day-sep") && first.textContent === lastSep) first.remove();
    var near = w.body.scrollHeight - w.body.scrollTop - w.body.clientHeight < 120;
    while (t.firstChild) w.list.appendChild(t.firstChild);
    if (near) toBottom(w);
  }
  function fill(w, d) {
    var el = w.el, av = el.querySelector(".dk-av");
    av.href = d.profile;
    if (d.avatar) { var im = document.createElement("img"); im.className = "avatar sm"; im.src = d.avatar; av.appendChild(im); }
    else { var sp = document.createElement("span"); sp.className = "avatar sm"; sp.style.background = d.color; sp.textContent = d.initials; av.appendChild(sp); }
    el.querySelector(".dk-wtitle b").textContent = d.name;
    el.querySelector(".dk-wtitle small").textContent = d.headline;
    var full = el.querySelector(".dk-full"); full.href = d.full; full.title = T("tFull"); full.innerHTML = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>';
    w.list.innerHTML = d.html; w.last = d.last_id; w.pollUrl = d.poll_url; w.sendUrl = d.send_url;
    toBottom(w);
    var note = "";
    if (d.pending) note = T("tPending"); else if (!d.can_send) note = d.error || (d.waiting ? T("tWait") : "");
    if (note) { w.note.hidden = false; w.note.textContent = note; if (d.pending) { var a = document.createElement("a"); a.href = d.full; a.textContent = " " + T("tOpen"); w.note.appendChild(a); } }
    var canType = d.can_send; w.form.hidden = !canType; w.input.placeholder = T("tType");
    if (canType) wire(w);
    w.timer = setInterval(function () { poll(w); }, 4000);
    if (canType) w.input.focus();
  }
  function poll(w) {
    if (document.hidden || w.busy || !w.pollUrl || w.el.classList.contains("min")) return;
    get(w.pollUrl + "?after=" + w.last).then(function (d) { if (d.count) { append(w, d.html); w.last = d.last_id; } }).catch(function () {});
  }
  function wire(w) {
    var grow = function () { w.input.style.height = "auto"; w.input.style.height = Math.min(w.input.scrollHeight, 90) + "px"; };
    w.input.addEventListener("input", grow);
    w.file.addEventListener("change", function () {
      var f = w.file.files[0]; w.attach.classList.toggle("has", !!f);
      w.input.placeholder = f ? "\uD83D\uDCCE " + f.name : T("tType");
      if (f) w.input.focus();
    });
    w.input.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); w.form.requestSubmit(); } });
    w.form.addEventListener("submit", function (e) {
      e.preventDefault();
      var text = w.input.value.trim(), f = w.file.files[0]; if ((!text && !f) || w.busy) return;
      w.busy = true;
      var fd = new FormData(); fd.append("body", text); if (f) fd.append("file", f);
      fetch(w.sendUrl, { method: "POST", body: fd, headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
        .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw d; return d; }); })
        .then(function (d) { w.input.value = ""; w.file.value = ""; w.attach.classList.remove("has"); w.input.placeholder = T("tType"); grow(); append(w, d.html); w.last = Math.max(w.last, d.last_id); toBottom(w); if (d.request_sent) { w.form.hidden = true; w.note.hidden = false; w.note.textContent = T("tWait"); } })
        .catch(function (err) { if (window.ProUI) ProUI.alert((err && err.error) || "Error", { kind: "error" }); })
        .then(function () { w.busy = false; w.input.focus(); });
    });
  }

  // ---------- unread badge + restore state
  function tickUnread() { if (document.hidden) return; get(document.body.dataset.unreadUrl || "/messages/unread/").then(function (d) { setCount(d.count); if (!panel.hidden) loadList(); }).catch(function () {}); }
  setInterval(tickUnread, 20000);
  window.ProDock = { open: openWin };
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-dock-open]"); if (!b) return;
    e.preventDefault(); openWin(parseInt(b.dataset.dockOpen, 10));
  });
  try {
    var st = JSON.parse(sessionStorage.getItem(KEY) || "null");
    if (st) { if (st.panel) togglePanel(true); (st.wins || []).slice(-MAX).forEach(openWin); }
  } catch (e) {}
})();
