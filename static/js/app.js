(function () {
  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  var body = document.body, lang = document.documentElement.lang || "en";

  // ---- ProUI: premium toasts + confirm/alert dialogs (browser alert()/confirm() ki jagah) ----
  var ICONS = {
    info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.8v.1"/></svg>',
    success: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/></svg>',
    error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 2.5 20h19z"/><path d="M12 10v4M12 17.2v.1"/></svg>'
  };
  var T = (window.PRO_TEXT || {});
  var ProUI = {
    toast: function (msg, type) {
      var box = document.querySelector(".toasts");
      if (!box) { box = document.createElement("div"); box.className = "toasts"; body.appendChild(box); }
      var t = document.createElement("div"); t.className = "toast " + (type || "info"); t.setAttribute("role", "status");
      t.textContent = msg; box.appendChild(t);
      setTimeout(function () { t.remove(); }, 4700);
    },
    dialog: function (o) {
      return new Promise(function (resolve) {
        var prev = document.activeElement, kind = o.kind || "info";
        var wrap = document.createElement("div"); wrap.className = "pro-modal";
        wrap.innerHTML = '<div class="pro-modal-card ' + kind + '" role="alertdialog" aria-modal="true" aria-labelledby="pm-t" aria-describedby="pm-m">' +
          '<span class="pm-ic">' + (ICONS[kind] || ICONS.info) + '</span><h3 id="pm-t"></h3><p id="pm-m"></p><div class="pm-actions"></div></div>';
        wrap.querySelector("h3").textContent = o.title || "";
        wrap.querySelector("p").textContent = o.message || "";
        if (!o.title) wrap.querySelector("h3").remove();
        var actions = wrap.querySelector(".pm-actions");
        var done = function (v) { document.removeEventListener("keydown", onKey, true); wrap.classList.add("out"); setTimeout(function () { wrap.remove(); if (prev && prev.focus) prev.focus(); }, 160); resolve(v); };
        var ok = document.createElement("button"); ok.type = "button"; ok.className = "btn " + (o.danger ? "btn-danger" : "btn-primary"); ok.textContent = o.ok || T.ok || "OK";
        ok.onclick = function () { done(true); };
        if (o.cancel !== false) {
          var no = document.createElement("button"); no.type = "button"; no.className = "btn btn-ghost"; no.textContent = o.cancel || T.cancel || "Cancel";
          no.onclick = function () { done(false); }; actions.appendChild(no);
        }
        actions.appendChild(ok);
        var onKey = function (e) {
          if (e.key === "Escape") { e.preventDefault(); done(false); }
          else if (e.key === "Tab") { var f = wrap.querySelectorAll("button"); if (!f.length) return; var a = f[0], z = f[f.length - 1];
            if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); } else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); } }
        };
        document.addEventListener("keydown", onKey, true);
        wrap.addEventListener("mousedown", function (e) { if (e.target === wrap && o.cancel !== false) done(false); });
        body.appendChild(wrap); ok.focus();
      });
    },
    confirm: function (message, o) { o = o || {}; o.message = message; o.kind = o.kind || "error"; return ProUI.dialog(o); },
    alert: function (message, o) { o = o || {}; o.message = message; o.cancel = false; return ProUI.dialog(o); }
  };
  window.ProUI = ProUI;
  window.alert = function (m) { ProUI.alert(String(m), { kind: "info" }); };  // safety net: koi purana alert() bhi premium dikhe

  // Per-page setup: runs on first load and again after every AJAX page swap (ajax.js), so it must be safe to call repeatedly.
  var chatTimer = null;
  function init() {

  // Like + Facebook-style reactions: hold (ya desktop par hover) karo to 6 reactions ka picker khulta hai.
  document.querySelectorAll("form.like-form").forEach(function (form) {
    if (form.dataset.pnInit) return; form.dataset.pnInit = "1";
    var btn = form.querySelector(".act"), pop = form.querySelector(".react-pop");
    var LABEL = { like: "Liked", love: "Love", haha: "Haha", wow: "Wow", sad: "Sad", angry: "Angry" };
    var holdT = null, hoverT = null, held = false;
    function labelFor(k) {
      var b = pop && pop.querySelector('[data-kind="' + k + '"]');
      return k === "like" ? form.dataset.likedText : (b ? b.getAttribute("title") : LABEL[k]);
    }
    function openPop() { if (pop) { pop.classList.add("open"); } }
    function closePop() { if (pop) { pop.classList.remove("open"); } }
    function send(kind) {
      closePop();
      var body = new URLSearchParams(); if (kind) body.set("kind", kind);
      fetch(form.action, { method: "POST", body: body, headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw 0; return r.json(); })
        .then(function (d) {
          btn.className = "act" + (d.liked ? " on r-" + d.kind : "");
          var ic = btn.querySelector(".r-ic"), lb = btn.querySelector(".r-label");
          if (d.liked) { ic.textContent = d.emoji; lb.textContent = labelFor(d.kind); ic.classList.remove("pop"); void ic.offsetWidth; ic.classList.add("pop"); }
          else { if (defIc) ic.innerHTML = defIc.innerHTML; lb.textContent = form.dataset.likeText; }
          var c = document.querySelector('[data-like-count="' + form.dataset.post + '"]');
          if (c) { c.textContent = d.count; c.classList.remove("bump"); void c.offsetWidth; c.classList.add("bump"); }
          var dv = form.parentNode.querySelector(".dislike-form .act.dis");
          if (dv && d.liked) { dv.classList.remove("on"); dv.setAttribute("aria-pressed", "false"); dv.querySelector(".dis-label").textContent = dv.closest("form").dataset.offText; }
        })
        .catch(function () { form.submit(); });
    }
    var defIc = form.querySelector(".r-def");
    form.addEventListener("submit", function (e) { e.preventDefault(); });
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      if (held) { held = false; return; }          // long-press ke baad click ko ignore karo
      send(btn.classList.contains("on") ? "" : "like");
    });
    function startHold() { held = false; clearTimeout(holdT); holdT = setTimeout(function () { held = true; openPop(); }, 450); }
    function endHold() { clearTimeout(holdT); }
    btn.addEventListener("touchstart", startHold, { passive: true });
    btn.addEventListener("touchend", endHold); btn.addEventListener("touchmove", endHold); btn.addEventListener("touchcancel", endHold);
    btn.addEventListener("mousedown", startHold); btn.addEventListener("mouseup", endHold);
    btn.addEventListener("contextmenu", function (e) { if (held) e.preventDefault(); });
    form.addEventListener("mouseenter", function () { clearTimeout(hoverT); hoverT = setTimeout(openPop, 500); });
    form.addEventListener("mouseleave", function () { clearTimeout(hoverT); hoverT = setTimeout(closePop, 250); });
    if (pop) pop.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-kind]"); if (!b) return;
      e.preventDefault(); held = false; send(b.dataset.kind);
    });
    document.addEventListener("click", function (e) { if (!form.contains(e.target)) closePop(); });
  });

  // Dislike: a private toggle. It removes the reaction you gave and never notifies the author.
  document.querySelectorAll("form.dislike-form").forEach(function (form) {
    if (form.dataset.pnInit) return; form.dataset.pnInit = "1";
    var btn = form.querySelector(".act");
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      fetch(form.action, { method: "POST", body: new URLSearchParams(), headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw 0; return r.json(); })
        .then(function (d) {
          btn.classList.toggle("on", d.disliked); btn.setAttribute("aria-pressed", d.disliked ? "true" : "false");
          btn.querySelector(".dis-label").textContent = d.disliked ? form.dataset.onText : form.dataset.offText;
          btn.classList.remove("shake"); void btn.offsetWidth; if (d.disliked) btn.classList.add("shake");
          var lf = form.parentNode.querySelector("form.like-form .act");
          if (lf && d.disliked) {
            lf.className = "act"; var ic = lf.querySelector(".r-ic"), def = form.parentNode.querySelector("form.like-form .r-def");
            if (ic && def) ic.innerHTML = def.innerHTML; var lb = lf.querySelector(".r-label"); if (lb) lb.textContent = lf.closest("form").dataset.likeText;
          }
          var c = document.querySelector('[data-like-count="' + form.dataset.post + '"]'); if (c) c.textContent = d.count;
          var art = form.closest("article.post");
          if (d.disliked && art && !art.querySelector("#comments") && window.__pnCollapse) {
            window.__pnCollapse(art, form.action, function () {
              btn.classList.remove("on"); btn.setAttribute("aria-pressed", "false"); btn.querySelector(".dis-label").textContent = form.dataset.offText;
            });
          }
        })
        .catch(function () { form.submit(); });
    });
  });

  // Confirm dialogs (translated text data-confirm me aata hai)
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    if (f.dataset.pnInit) return; f.dataset.pnInit = "1";
    f.addEventListener("submit", function (e) {
      if (f.dataset.confirmed === "1") return;
      e.preventDefault();
      var danger = !/^(unarchive|accept)/.test(f.dataset.confirmKind || "");
      ProUI.confirm(f.dataset.confirm, { title: f.dataset.confirmTitle || T.sure || "", ok: f.dataset.confirmOk || T.yes || "Yes, continue", danger: danger }).then(function (yes) {
        if (!yes) return;
        f.dataset.confirmed = "1";
        var sb = e.submitter;
        if (f.requestSubmit) { try { sb ? f.requestSubmit(sb) : f.requestSubmit(); } catch (x) { f.submit(); } }
        else { if (sb && sb.name) { var h = document.createElement("input"); h.type = "hidden"; h.name = sb.name; h.value = sb.value; f.appendChild(h); } f.submit(); }
        setTimeout(function () { delete f.dataset.confirmed; }, 0);
      });
    });
  });

  // Composer: attachments (photos, video, documents) with thumbnails, drag and drop, paste and removable chips
  document.querySelectorAll("input.js-attach").forEach(function (inp) {
    if (inp.dataset.attInit) return; inp.dataset.attInit = "1";
    var form = inp.closest("form"), box = form && form.querySelector(".att-list"); if (!box) return;
    var max = parseInt(inp.dataset.max || "8", 10), files = [], urls = [];
    function fmt(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
    function ext(f) { return f.name.split(".").pop().toLowerCase(); }
    function isImg(f) { return /^(jpe?g|png|gif|webp)$/.test(ext(f)); }
    function kind(f) { return isImg(f) ? "🖼" : /^(mp4|webm|mov|m4v)$/.test(ext(f)) ? "🎬" : "📄"; }
    function sync() {
      var dt = new DataTransfer(); files.forEach(function (f) { dt.items.add(f); }); inp.files = dt.files;
      urls.forEach(function (u) { URL.revokeObjectURL(u); }); urls = [];
      box.innerHTML = ""; box.hidden = !files.length;
      files.forEach(function (f, i) {
        var c = document.createElement("span"); c.className = "att-chip";
        if (isImg(f)) {
          var u = URL.createObjectURL(f); urls.push(u); c.classList.add("has-thumb");
          var im = document.createElement("img"); im.src = u; im.alt = ""; im.className = "att-thumb"; c.appendChild(im);
        }
        var t = document.createElement("span"); t.textContent = (isImg(f) ? "" : kind(f) + " ") + f.name.slice(0, 28) + " · " + fmt(f.size);
        var x = document.createElement("button"); x.type = "button"; x.setAttribute("aria-label", "Remove"); x.textContent = "×";
        x.addEventListener("click", function () { files.splice(i, 1); sync(); });
        c.appendChild(t); c.appendChild(x); box.appendChild(c);
      });
    }
    function add(list) {
      var n = 0; Array.prototype.forEach.call(list, function (f) { if (files.length < max) { files.push(f); n++; } });
      if (list.length > n && window.ProUI) ProUI.toast((T.attMax || "You can attach up to") + " " + max, "info");
      sync();
    }
    inp.addEventListener("change", function () { add(inp.files); });
    inp._addFiles = add;
    // drag and drop anywhere on the composer (or the dashed drop zone)
    var depth = 0, host = form.closest("dialog") || form;
    function hasFiles(e) { var t = e.dataTransfer && e.dataTransfer.types; return t && Array.prototype.indexOf.call(t, "Files") >= 0; }
    form.addEventListener("dragenter", function (e) { if (hasFiles(e)) { depth++; form.classList.add("drag-over"); } });
    form.addEventListener("dragover", function (e) { if (hasFiles(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
    form.addEventListener("dragleave", function (e) { if (hasFiles(e) && --depth <= 0) { depth = 0; form.classList.remove("drag-over"); } });
    form.addEventListener("drop", function (e) {
      if (!hasFiles(e)) return; e.preventDefault(); depth = 0; form.classList.remove("drag-over");
      add(e.dataTransfer.files);
    });
    form.addEventListener("paste", function (e) {
      var items = (e.clipboardData && e.clipboardData.files) || []; var imgs = [];
      Array.prototype.forEach.call(items, function (f) { if (/^image\//.test(f.type)) imgs.push(f.name ? f : new File([f], "pasted-" + Date.now() + ".png", { type: f.type })); });
      if (imgs.length) { e.preventDefault(); add(imgs); }
    });
    var dz = form.querySelector(".pd-drop");
    if (dz) {
      dz.addEventListener("click", function () { inp.click(); });
      dz.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inp.click(); } });
    }
  });

  // "Start a post" popup (LinkedIn style): audience selector, country picker, drag and drop zone
  (function () {
    var dlg = document.getElementById("post-dialog"); if (!dlg || dlg.dataset.pdInit) return; dlg.dataset.pdInit = "1";
    var f = dlg.querySelector("form"), aInput = f.querySelector(".pd-aud-input"), panel = f.querySelector(".pd-aud-panel"), main = f.querySelector(".pd-main"), bar = f.querySelector(".pd-bar");
    var regBox = f.querySelector(".pd-regions"), regs = f.querySelectorAll('input[name=regions]'), label = f.querySelector(".pd-aud-label"), cnt = f.querySelector(".pd-reg-count");
    function chosen() { return Array.prototype.filter.call(regs, function (c) { return c.checked; }); }
    function refresh() {
      var v = (f.querySelector("input[name=pd_aud]:checked") || {}).value || "public";
      aInput.value = v; regBox.hidden = v !== "regions";
      var n = chosen().length;
      cnt.textContent = n ? n + " " + f.dataset.lRegions : "";
      var ch = chosen(), nm = n === 1 ? (ch[0].parentNode.textContent || "").trim() : "";
      label.textContent = v === "public" ? f.dataset.lPublic : v === "connections" ? f.dataset.lConnections : (nm || (n ? n + " " + f.dataset.lRegions : f.dataset.lRegions));
    }
    function togglePanel(show) { panel.hidden = !show; main.hidden = show; bar.hidden = show; }
    f.querySelector(".pd-aud-btn").addEventListener("click", function () { togglePanel(panel.hidden); });
    f.querySelector(".pd-aud-done").addEventListener("click", function () {
      var v = aInput.value;
      if (v === "regions" && !chosen().length) { if (window.ProUI) ProUI.toast(T.pickCountry || "Choose at least one country.", "error"); return; }
      togglePanel(false);
    });
    f.querySelectorAll("input[name=pd_aud]").forEach(function (r) { r.addEventListener("change", refresh); });
    regs.forEach(function (c) { c.addEventListener("change", refresh); });
    var search = f.querySelector(".pd-reg-search");
    if (search) search.addEventListener("input", function () {
      var q = search.value.trim().toLowerCase();
      f.querySelectorAll(".pd-reg").forEach(function (l) { l.hidden = q && l.dataset.name.indexOf(q) < 0; });
    });
    var my = f.querySelector(".pd-my-country");
    if (my) my.addEventListener("click", function () {
      var code = f.dataset.myCountry; regs.forEach(function (c) { c.checked = c.value === code; }); refresh();
    });
    function close() { if (dlg.open) dlg.close(); }
    f.querySelector(".pd-close").addEventListener("click", close);
    dlg.addEventListener("mousedown", function (e) { if (e.target === dlg) close(); });
    dlg.addEventListener("close", function () { togglePanel(false); });
    f.addEventListener("submit", function (e) {
      if (aInput.value === "regions" && !chosen().length) { e.preventDefault(); togglePanel(true); if (window.ProUI) ProUI.toast(T.pickCountry || "Choose at least one country.", "error"); }
    });
    document.querySelectorAll(".js-open-post").forEach(function (b) {
      b.addEventListener("click", function () {
        if (!dlg.open) dlg.showModal();
        var what = b.dataset.open;
        setTimeout(function () {
          if (what === "media") { var i = f.querySelector("input.js-attach"); if (i) i.click(); }
          else if (what === "poll") { var p = f.querySelector(".js-poll-toggle"); if (p && !p.classList.contains("on")) p.click(); }
          else { var ed = f.querySelector(".rte-area") || f.querySelector("textarea"); if (ed) ed.focus(); }
        }, 30);
      });
    });
    refresh();
  })();

  // Composer: poll box (inputs are disabled while hidden so empty polls are never sent)
  document.querySelectorAll(".js-poll-toggle").forEach(function (b) {
    var box = b.nextElementSibling; if (!box || !box.classList.contains("poll-box")) return;
    b.addEventListener("click", function () {
      box.hidden = !box.hidden;
      box.querySelectorAll("input,select").forEach(function (i) { i.disabled = box.hidden; });
      b.classList.toggle("on", !box.hidden);
    });
  });

  // Toasts auto remove
  setTimeout(function () { document.querySelectorAll(".toast").forEach(function (t) { t.remove(); }); }, 4600);

  // Experience form: "currently work here" ho to end date disable
  var cur = document.getElementById("id_is_current"), end = document.getElementById("id_end_date");
  if (cur && end) {
    var sync = function () { end.disabled = cur.checked; if (cur.checked) end.value = ""; };
    cur.addEventListener("change", sync); sync();
  }

  // Live clock (user ke timezone me)
  var tz = body.dataset.tz;
  var tick = function () {
    var ct = document.getElementById("clock-time"), cd = document.getElementById("clock-date");
    if (!ct || !tz) return;
    try {
      var d = new Date();
      ct.textContent = d.toLocaleTimeString(lang, { timeZone: tz, hour: "2-digit", minute: "2-digit" });
      if (cd) cd.textContent = d.toLocaleDateString(lang, { timeZone: tz, weekday: "long", day: "numeric", month: "long" });
    } catch (e) {}
  };
  tick();
  if (!window.__pnClock) window.__pnClock = setInterval(tick, 15000);


  // ---------- Share dialog ----------
  var dlg = document.getElementById("share-dialog");
  if (dlg && !dlg.dataset.pnInit) {
    dlg.dataset.pnInit = "1";
    var repostForm = document.getElementById("pane-repost"), sendForm = document.getElementById("pane-send"), copyPane = document.getElementById("pane-copy"), waPane = document.getElementById("pane-whatsapp");
    var panes = { repost: repostForm, send: sendForm, whatsapp: waPane, copy: copyPane }, loaded = false;
    var showPane = function (name) {
      Object.keys(panes).forEach(function (k) { panes[k].hidden = k !== name; });
      dlg.querySelectorAll(".seg button").forEach(function (b) { b.classList.toggle("on", b.dataset.pane === name); });
      if (name === "send" && !loaded) {
        loaded = true;
        fetch(dlg.dataset.targetsUrl, { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
          .then(function (r) { return r.text(); })
          .then(function (h) { document.getElementById("share-targets").innerHTML = h; })
          .catch(function () { loaded = false; });
      }
    };
    dlg.querySelectorAll(".seg button").forEach(function (b) { b.addEventListener("click", function () { showPane(b.dataset.pane); }); });
    document.addEventListener("click", function (e) {
      var btn = e.target.closest(".js-share");
      if (!btn) return;
      repostForm.action = btn.dataset.repostUrl; sendForm.action = btn.dataset.sendUrl;
      document.getElementById("share-author").textContent = btn.dataset.author;
      document.getElementById("share-excerpt").textContent = btn.dataset.excerpt;
      document.getElementById("share-link").value = location.origin + btn.dataset.link;
      var wa = document.getElementById("share-wa");
      if (wa) wa.href = "https://wa.me/?text=" + encodeURIComponent((btn.dataset.excerpt ? btn.dataset.excerpt + "\n" : "") + location.origin + btn.dataset.link);
      var own = !!btn.dataset.own;
      document.getElementById("share-own-note").hidden = !own;
      document.getElementById("share-repost-btn").disabled = own;
      var cb = document.getElementById("share-copy-btn"); cb.textContent = cb.dataset.label;
      sendForm.querySelectorAll("input[type=checkbox]").forEach(function (c) { c.checked = false; });
      showPane("repost");
      if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
    });
    dlg.addEventListener("click", function (e) { if (e.target === dlg || e.target.closest("[data-close]")) dlg.close(); });
    document.getElementById("share-filter").addEventListener("input", function () {
      var q = this.value.trim().toLowerCase();
      dlg.querySelectorAll("#share-targets .target").forEach(function (t) { t.hidden = q && t.dataset.name.indexOf(q) === -1; });
    });
    document.getElementById("share-copy-btn").addEventListener("click", function () {
      var inp = document.getElementById("share-link"), b = this;
      var done = function () { b.textContent = b.dataset.done; };
      inp.select();
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(inp.value).then(done, function () { document.execCommand("copy"); done(); });
      else { try { document.execCommand("copy"); } catch (e) {} done(); }
    });
  }

  // ---------- Messages badge (har 25 sec) ----------
  var unreadUrl = body.dataset.unreadUrl;
  if (unreadUrl && !window.__pnBadge) {
    window.__pnBadge = setInterval(function () {
      var badge = document.getElementById("msg-badge");
      if (!badge || document.hidden) return;
      fetch(unreadUrl, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (d) {
        badge.textContent = d.count; badge.hidden = !d.count;
      }).catch(function () {});
    }, 25000);
  }

  // ---------- Notification + request badges (same rhythm) ----------
  var pollUrl = body.dataset.pollUrl;
  if (pollUrl && !window.__pnPoll) {
    window.__pnPoll = setInterval(function () {
      if (document.hidden) return;
      fetch(pollUrl, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (d) {
        [["nt-badge", d.notifications], ["req-badge", d.requests]].forEach(function (x) {
          var b = document.getElementById(x[0]); if (!b) return;
          if (b.textContent.trim() !== String(x[1])) { b.textContent = x[1]; if (x[1]) { b.classList.remove("bump"); void b.offsetWidth; b.classList.add("bump"); } }
          b.hidden = !x[1];
        });
      }).catch(function () {});
    }, 25000);
  }

  // ---------- Chat ----------
  var filter = document.getElementById("chat-filter");
  if (filter) filter.addEventListener("input", function () {
    var q = filter.value.trim().toLowerCase();
    document.querySelectorAll("#chat-items .chat-item").forEach(function (a) { a.hidden = q && a.dataset.name.indexOf(q) === -1; });
  });
  var tb = document.getElementById("thread-body");
  if (tb) {
    var list = document.getElementById("msg-list"), form = document.getElementById("chat-form"), input = document.getElementById("chat-input");
    var last = parseInt(tb.dataset.last || "0", 10), busy = false;
    var toBottom = function () { tb.scrollTop = tb.scrollHeight; };
    var append = function (html) {
      if (!html) return;
      var t = document.createElement("div"); t.innerHTML = html;
      var seps = list.querySelectorAll(".day-sep"), lastSep = seps.length ? seps[seps.length - 1].textContent : null;
      var first = t.firstElementChild;
      if (first && first.classList.contains("day-sep") && first.textContent === lastSep) first.remove();
      var hint = document.getElementById("thread-hint"); if (hint) hint.remove();
      var near = tb.scrollHeight - tb.scrollTop - tb.clientHeight < 140;
      while (t.firstChild) list.appendChild(t.firstChild);
      if (near) toBottom();
    };
    var markSeen = function (upto) {
      list.querySelectorAll(".msg.mine").forEach(function (m) {
        if (parseInt(m.dataset.id, 10) <= upto) {
          var tk = m.querySelector(".ticks");
          if (tk && !tk.classList.contains("seen")) { tk.classList.add("seen"); tk.appendChild(tk.querySelector("svg").cloneNode(true)); }
        }
      });
    };
    toBottom();
    var poll = function () {
      if (document.hidden || busy) return;
      fetch(tb.dataset.pollUrl + "?after=" + last, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (d) {
        if (d.count) { append(d.html); last = d.last_id; }
        if (d.seen_upto) markSeen(d.seen_upto);
      }).catch(function () {});
    };
    clearInterval(chatTimer); chatTimer = setInterval(poll, 4000);
    if (form) {
      var grow = function () { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px"; };
      input.addEventListener("input", grow);
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
      });
      var fileIn0 = document.getElementById("chat-file"), chip = document.getElementById("chat-att");
      var clearFile = function () { if (fileIn0) { fileIn0.value = ""; } if (chip) chip.hidden = true; };
      if (fileIn0 && chip) {
        fileIn0.addEventListener("change", function () {
          var f = fileIn0.files[0];
          if (!f) { chip.hidden = true; return; }
          chip.querySelector(".att-name").textContent = f.name + " (" + (f.size >= 1048576 ? (f.size / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(f.size / 1024)) + " KB") + ")";
          chip.hidden = false; input.focus();
        });
        chip.querySelector(".att-x").addEventListener("click", clearFile);
      }
      var locBtn = document.getElementById("chat-loc");
      if (locBtn) locBtn.addEventListener("click", function () {
        if (!navigator.geolocation) { ProUI.alert(T.noGeo || "Your browser cannot share location.", { kind: "error" }); return; }
        if (busy) return;
        ProUI.confirm(T.shareLoc || "Share your current location with this person?", { kind: "info", title: T.shareLocTitle || "Share location", ok: T.share || "Share" }).then(function (ok) {
          if (!ok) return;
          busy = true; locBtn.classList.add("busy");
          navigator.geolocation.getCurrentPosition(function (pos) {
            var fd = new FormData(); fd.append("lat", pos.coords.latitude.toFixed(5)); fd.append("lng", pos.coords.longitude.toFixed(5)); fd.append("label", T.myLocation || "My location");
            fetch(locBtn.dataset.url, { method: "POST", body: fd, headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
              .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw d; return d; }); })
              .then(function (d) { append(d.html); last = Math.max(last, d.last_id); toBottom(); if (d.request_sent) ProUI.toast(T.requestSent || "Message request sent", "success"); })
              .catch(function (err) { ProUI.alert((err && err.error) || T.error || "Something went wrong.", { kind: "error" }); })
              .then(function () { busy = false; locBtn.classList.remove("busy"); });
          }, function () { busy = false; locBtn.classList.remove("busy"); ProUI.alert(T.geoDenied || "Location permission was denied. Allow it in your browser and try again.", { kind: "error" }); }, { enableHighAccuracy: true, timeout: 15000 });
        });
      });
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        var fileIn = document.getElementById("chat-file");
        var text = input.value.trim(); if ((!text && !(fileIn && fileIn.files.length)) || busy) return;
        busy = true;
        var fd = new FormData(form);
        fetch(form.action, { method: "POST", body: fd, headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
          .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw d; return d; }); })
          .then(function (d) { input.value = ""; clearFile(); grow(); append(d.html); last = Math.max(last, d.last_id); toBottom(); if (d.request_sent) ProUI.toast(T.requestSent || "Message request sent", "success"); })
          .catch(function (err) { ProUI.alert((err && err.error) || T.error || "Something went wrong.", { kind: "error", title: T.cantSend || "Message not sent" }); })
          .then(function () { busy = false; input.focus(); });
      });
      input.focus();
    }
  }

  }
  init(); (window.ProInit = window.ProInit || {}).app = init;


  // Theme toggle (light / dark) and Instagram-style double-tap to like. Document-level, bound once.
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-theme-toggle]"); if (!b) return;
    var dark = document.documentElement.dataset.theme !== "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    try { localStorage.setItem("pn_theme", dark ? "dark" : "light"); } catch (x) {}
  });
  document.addEventListener("dblclick", function (e) {
    var m = e.target.closest && e.target.closest(".post-img, .pm img, .pm-video"); if (!m) return;
    var post = m.closest(".post"); if (!post) return;
    var btn = post.querySelector(".like-form .act");
    var h = document.createElement("span"); h.className = "heart-burst"; h.innerHTML = "&#10084;";
    var r = m.getBoundingClientRect(), pr = post.getBoundingClientRect();
    h.style.left = (e.clientX - pr.left) + "px"; h.style.top = (e.clientY - pr.top) + "px";
    post.appendChild(h); setTimeout(function () { h.remove(); }, 900);
    if (btn && !btn.classList.contains("on")) btn.click();
  });

  // Dropdown menus: bahar click par band
  document.addEventListener("click", function (e) {
    document.querySelectorAll("details.drop[open], details.auth-lang[open]").forEach(function (d) { if (!d.contains(e.target)) d.removeAttribute("open"); });
  });
})();

// Live sessions: countdown labels and the "Join here" embed (bound once, works after AJAX navigation)
(function () {
  if (window.__liveInit) return; window.__liveInit = true;
  function pad(n) { return n < 10 ? "0" + n : "" + n; }
  function tick() {
    document.querySelectorAll("[data-live-ts]").forEach(function (el) {
      var t = Date.parse(el.getAttribute("data-live-ts")); if (isNaN(t)) return;
      var d = Math.floor((t - Date.now()) / 1000);
      var big = el.hasAttribute("data-live-big");
      if (d <= 0) { if (big) el.textContent = "00:00:00"; return; }
      var days = Math.floor(d / 86400), h = Math.floor((d % 86400) / 3600), m = Math.floor((d % 3600) / 60), sec = d % 60;
      if (big) el.textContent = (days ? days + "d " : "") + pad(h) + ":" + pad(m) + ":" + pad(sec);
    });
  }
  setInterval(tick, 1000); tick();
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-live-embed]"); if (!b) return;
    var box = document.getElementById("live-frame"); if (!box) return;
    box.innerHTML = ""; var f = document.createElement("iframe");
    f.src = b.getAttribute("data-live-embed"); f.allow = "camera; microphone; display-capture; autoplay; fullscreen; clipboard-write";
    f.setAttribute("allowfullscreen", ""); box.appendChild(f); box.hidden = false; b.hidden = true;
    box.scrollIntoView({ behavior: "smooth", block: "center" });
  });
})();


// ---- Phase 26: post menu, "see more", hide + undo, replies, schedule ----
(function () {
  if (window.__p26Init) return; window.__p26Init = true;
  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  var L = window.PRO_TEXT || {};
  function post(url) {
    return fetch(url, { method: "POST", body: new URLSearchParams(), headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" });
  }
  // collapse a post after Dislike / Not interested, with an Undo link
  window.__pnCollapse = function (art, url, onUndo) {
    if (art.classList.contains("collapsed")) return;
    art.classList.add("collapsed");
    var note = document.createElement("div");
    note.className = "post-collapsed";
    note.innerHTML = '<span></span><button type="button" class="btn btn-ghost btn-sm"></button>';
    note.firstChild.textContent = document.body.dataset.hiddenText || "Thanks. We will show you fewer posts like this.";
    note.lastChild.textContent = document.body.dataset.undoText || "Undo";
    note.lastChild.addEventListener("click", function () {
      post(url).then(function () { art.classList.remove("collapsed"); note.remove(); if (onUndo) onUndo(); });
    });
    art.appendChild(note);
  };
  document.addEventListener("submit", function (e) {
    var f = e.target.closest && e.target.closest("form.hide-form");
    if (!f) return;
    e.preventDefault();
    var art = f.closest("article.post");
    post(f.action).then(function (r) { return r.json(); }).then(function (d) {
      var m = f.closest("details"); if (m) m.open = false;
      if (d.hidden && art && !art.querySelector("#comments")) window.__pnCollapse(art, f.action);
      else if (d.hidden) location.href = "/";
    }).catch(function () { f.submit(); });
  });
  document.addEventListener("click", function (e) {
    var cp = e.target.closest(".js-copy-link");
    if (cp) {
      var url = location.origin + cp.dataset.link;
      var done = function () { var sp = cp.querySelector("span"), t = sp.textContent; sp.textContent = cp.dataset.done; setTimeout(function () { sp.textContent = t; var m = cp.closest("details"); if (m) m.open = false; }, 900); };
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(done, done); else done();
      return;
    }
    var rb = e.target.closest(".c-reply-btn");
    if (rb) { var f = document.getElementById(rb.dataset.target); if (f) { f.hidden = !f.hidden; if (!f.hidden) { var t = f.querySelector("textarea"); if (t) t.focus(); } } return; }
    var sm = e.target.closest(".see-more");
    if (sm) { var b = sm.previousElementSibling; b.classList.remove("clamped"); sm.remove(); return; }
    var sc = e.target.closest(".js-sched-clear");
    if (sc) { var i = sc.parentNode.querySelector("input"); if (i) i.value = ""; return; }
    document.querySelectorAll("details.pm-menu[open]").forEach(function (d) { if (!d.contains(e.target)) d.open = false; });
  });
  var seeMore = document.body.dataset.seeMore || "…see more";
  function scan() {
    document.querySelectorAll(".post-body:not(.full):not([data-sm])").forEach(function (b) {
      b.dataset.sm = "1";
      b.classList.add("clamped");
      if (b.scrollHeight <= b.clientHeight + 4) { b.classList.remove("clamped"); return; }
      var btn = document.createElement("button");
      btn.type = "button"; btn.className = "see-more"; btn.textContent = seeMore;
      b.parentNode.insertBefore(btn, b.nextSibling);
    });
  }
  var tm; new MutationObserver(function () { clearTimeout(tm); tm = setTimeout(scan, 80); }).observe(document.body, { childList: true, subtree: true });
  scan(); window.addEventListener("load", scan);
})();
