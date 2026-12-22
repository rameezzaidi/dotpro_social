/* ProNet AJAX layer: links and forms work without a full page reload.
   - Same-origin links and forms are fetched in the background; only <main>, the top bar, the title and the toasts are swapped.
   - Back / forward buttons, scroll position, a thin progress bar and Django messages (as toasts) all keep working.
   - Anything that cannot be swapped safely (login / logout, language change, pages with their own inline scripts, the chat page,
     downloads, other sites) falls back to a normal page load, so nothing breaks if this file fails or JS is off.
   Opt out per element with data-no-ajax. */
(function () {
  if (window.__pnAjax || !window.fetch || !window.DOMParser || !history.pushState) return;
  window.__pnAjax = true;
  var body = document.body, T = window.PRO_TEXT || {};
  var KNOWN = { app: 1, editor: 1, media: 1, suggest: 1, profile: 1, dock: 1, ajax: 1 };   // scripts that can re-run safely after a swap
  var SKIP = /^\/(admin|static|media|private|i18n|__debug__)(\/|$)/;
  var ctl = null, seq = 0, cur = location.pathname + location.search;

  function sname(src) { return (src || "").split("?")[0].split("/").pop().replace(/\.js$/, ""); }
  function pageScripts(root) { var box = root.querySelector("#page-scripts"); return box ? [].slice.call(box.querySelectorAll("script")) : []; }
  function isHeavy(root) { return pageScripts(root).some(function (s) { return !s.getAttribute("src") || !KNOWN[sname(s.getAttribute("src"))]; }); }
  function inChat(p) { return /^\/messages(\/|$)/.test(p); }
  function sheets(root) { return [].map.call(root.querySelectorAll("link[rel=stylesheet]"), function (l) { return l.getAttribute("href"); }).join("|"); }
  var heavy = isHeavy(document);

  // ---------- progress bar
  var bar = document.createElement("div"); bar.id = "pn-bar"; body.appendChild(bar);
  var barT = null;
  var progress = {
    start: function () { clearTimeout(barT); barT = setTimeout(function () { bar.className = "on"; bar.style.width = "0"; void bar.offsetWidth; bar.style.width = "72%"; }, 90); },
    done: function () { clearTimeout(barT); if (bar.className !== "on") return; bar.style.width = "100%"; setTimeout(function () { bar.className = ""; bar.style.width = "0"; }, 220); }
  };

  // ---------- messages survive a full reload
  function stash(msgs) { try { if (msgs.length) sessionStorage.setItem("pn_toasts", JSON.stringify(msgs)); } catch (e) {} }
  function showToasts(msgs) {
    var box = document.querySelector(".toasts"); if (box) box.innerHTML = "";
    msgs.forEach(function (m) { if (window.ProUI) ProUI.toast(m.t, m.c); });
  }
  try {
    var st = JSON.parse(sessionStorage.getItem("pn_toasts") || "null"); sessionStorage.removeItem("pn_toasts");
    if (st && st.length) showToasts(st);
  } catch (e) {}

  function full(url, o) { progress.done(); if (o && o.push === false) location.reload(); else location.assign(url); }

  function incompatible(doc, fu) {
    var nb = doc.body, ob = body;
    return !doc.querySelector("main") || isHeavy(doc) || inChat(fu.pathname) || sheets(doc) !== sheets(document) ||
      nb.dataset.uid !== ob.dataset.uid || (nb.dataset.lang || "") !== (ob.dataset.lang || "") || (nb.dataset.tz || "") !== (ob.dataset.tz || "") ||
      doc.documentElement.lang !== document.documentElement.lang || doc.documentElement.dir !== document.documentElement.dir;
  }

  function loadScript(src) {
    return new Promise(function (res) {
      var s = document.createElement("script"); s.src = src; s.onload = s.onerror = function () { res(); }; document.body.appendChild(s);
    });
  }
  function ensureScripts(doc) {
    var jobs = [];
    pageScripts(doc).forEach(function (s) {
      var src = s.getAttribute("src"), base = src.split("?")[0];
      var have = [].some.call(document.scripts, function (x) { return (x.getAttribute("src") || "").split("?")[0] === base; });
      if (!have) jobs.push(loadScript(src));
    });
    return Promise.all(jobs);
  }
  function runInits() {
    var I = window.ProInit || {};
    Object.keys(I).forEach(function (k) { try { I[k](); } catch (e) { if (window.console) console.error(k, e); } });
    document.dispatchEvent(new CustomEvent("pronet:load"));
  }

  function nonHtml(r, u, o) {
    progress.done();
    if (!o.method || o.method === "GET") { location.assign(u.href); return; }
    return r.blob().then(function (b) {
      var a = document.createElement("a"), cd = r.headers.get("content-disposition") || "", m = /filename="?([^";]+)/.exec(cd);
      a.href = URL.createObjectURL(b); a.download = m ? m[1] : "download"; body.appendChild(a); a.click(); a.remove();
    });
  }

  function apply(html, finalUrl, o, r) {
    var doc = new DOMParser().parseFromString(html, "text/html"), fu = new URL(finalUrl, location.href);
    var msgs = [].map.call(doc.querySelectorAll(".toasts .toast"), function (t) { return { t: t.textContent.trim(), c: t.className.replace("toast", "").trim() || "info" }; });
    if (incompatible(doc, fu)) {
      if (o.method && o.method !== "GET" && !r.redirected) {           // rendered answer to a POST: show it as is
        history.pushState({ pn: 1, y: 0 }, "", fu.href); document.open(); document.write(html); document.close(); return;
      }
      stash(msgs); return full(fu.href, o);
    }
    ensureScripts(doc).then(function () {
      var here = location.pathname + location.search, there = fu.pathname + fu.search;
      var keep = !!o.method && o.method !== "GET" && here === there;       // a form that came back to the same page: stay where you are
      var y = window.scrollY;
      document.title = doc.title;
      body.className = doc.body.className;
      var om = document.querySelector("main"), nm = doc.querySelector("main");
      om.className = nm.className; om.innerHTML = nm.innerHTML;
      var oc = document.getElementById("pn-chrome"), nc = doc.getElementById("pn-chrome"); if (oc && nc) oc.innerHTML = nc.innerHTML;
      var tok = doc.querySelector('meta[name="csrf-token"]'), otok = document.querySelector('meta[name="csrf-token"]');
      if (tok && otok) otok.content = tok.content;
      if (o.push !== false) {
        try { history.replaceState({ pn: 1, y: y }, ""); } catch (e) {}
        if (here === there && !fu.hash || keep) history.replaceState({ pn: 1, y: 0 }, "", fu.href);
        else history.pushState({ pn: 1, y: 0 }, "", fu.href);
      }
      cur = location.pathname + location.search;
      heavy = false;
      document.querySelectorAll("form.is-busy").forEach(function (f) { f.classList.remove("is-busy"); });
      runInits();
      showToasts(msgs);
      if (keep) window.scrollTo(0, y);
      else if (o.scroll != null) window.scrollTo(0, o.scroll);
      else if (fu.hash && document.getElementById(decodeURIComponent(fu.hash.slice(1)))) document.getElementById(decodeURIComponent(fu.hash.slice(1))).scrollIntoView();
      else window.scrollTo(0, 0);
      progress.done();
    });
  }

  function go(url, o) {
    o = o || {};
    var u = new URL(url, location.href);
    var post = o.method && o.method !== "GET";
    if (!post && (heavy || inChat(location.pathname) || inChat(u.pathname))) return full(u.href, o);
    if (ctl) ctl.abort(); ctl = new AbortController(); var my = ++seq;
    progress.start();
    var init = { method: o.method || "GET", credentials: "same-origin", headers: { "X-Pronet-Ajax": "1" }, signal: ctl.signal, redirect: "follow" };
    if (o.body) init.body = o.body;
    fetch(u.href, init).then(function (r) {
      if (my !== seq) return;
      if (!/text\/html/.test(r.headers.get("content-type") || "")) return nonHtml(r, u, o);
      return r.text().then(function (t) { if (my === seq) apply(t, r.url || u.href, o, r); });
    }).catch(function (e) {
      if (e && e.name === "AbortError") return;
      progress.done();
      document.querySelectorAll("form.is-busy").forEach(function (f) { f.classList.remove("is-busy"); });
      if (post) { if (window.ProUI) ProUI.toast(T.error || "Something went wrong. Please try again.", "error"); }
      else full(u.href, o);
    });
  }
  window.ProNav = { go: function (url) { go(url, {}); } };

  // ---------- links
  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest("a[href]"); if (!a) return;
    if ((a.target && a.target !== "_self") || a.hasAttribute("download") || a.closest("[data-no-ajax]")) return;
    var h = a.getAttribute("href");
    if (!h || h.charAt(0) === "#" || /^(mailto:|tel:|javascript:|sms:|whatsapp:|data:)/i.test(h)) return;
    var u = new URL(a.href, location.href);
    if (u.origin !== location.origin || SKIP.test(u.pathname)) return;
    if (u.pathname + u.search === location.pathname + location.search && u.hash) return;      // same-page anchor
    if (heavy || inChat(location.pathname) || inChat(u.pathname)) return;
    e.preventDefault(); go(u.href, {});
  });

  // ---------- forms
  document.addEventListener("submit", function (e) {
    var f = e.target; if (e.defaultPrevented || !(f instanceof HTMLFormElement)) return;
    if (f.closest("[data-no-ajax]") || (f.target && f.target !== "_self") || heavy || inChat(location.pathname)) return;
    var sb = e.submitter, method = ((sb && sb.getAttribute("formmethod")) || f.getAttribute("method") || "get").toUpperCase();
    if (method !== "GET" && method !== "POST") return;
    var action = (sb && sb.getAttribute("formaction")) || f.getAttribute("action") || location.href;
    var u = new URL(action, location.href);
    if (u.origin !== location.origin || SKIP.test(u.pathname) || inChat(u.pathname)) return;
    if (f.classList.contains("is-busy")) { e.preventDefault(); return; }
    var fd; try { fd = new FormData(f, sb); } catch (x) { fd = new FormData(f); }
    e.preventDefault();
    f.classList.add("is-busy");
    if (method === "GET") {
      u.search = "";
      fd.forEach(function (v, k) { if (typeof v === "string") u.searchParams.append(k, v); });
      go(u.href, {});
    } else go(u.href, { method: "POST", body: fd });
  });

  // ---------- back / forward
  try { history.scrollRestoration = "manual"; } catch (e) {}
  try { history.replaceState({ pn: 1, y: window.scrollY }, ""); } catch (e) {}
  var sT = null;
  window.addEventListener("scroll", function () { clearTimeout(sT); sT = setTimeout(function () { try { history.replaceState({ pn: 1, y: window.scrollY }, ""); } catch (e) {} }, 150); }, { passive: true });
  window.addEventListener("popstate", function (e) {
    if (location.pathname + location.search === cur) return;            // only the #hash changed
    go(location.href, { push: false, scroll: (e.state && e.state.y) || 0 });
  });
})();
