/* Autocomplete for skills, cities, companies and universities. Companies / universities bring their logo along.
   Options on the input: data-multi (comma separated list, completes the last item), data-all (skills: include ones I already have),
   data-part="first" (cities: keep only the city name, handy for filters). */
(function () {
  function run() {
  var inputs = document.querySelectorAll("input[data-suggest]");
  if (!inputs.length) return;
  var base = "/me/lookup/";

  function initials(s) { return (s || "?").trim().split(/\s+/).slice(0, 2).map(function (w) { return w[0]; }).join("").toUpperCase(); }
  function logoEl(item, cls) {
    var box = document.createElement("span"); box.className = cls || "sg-logo";
    var fb = document.createElement("i"); fb.textContent = initials(item.name); box.appendChild(fb);
    if (item.logo) {
      var im = document.createElement("img"); im.alt = ""; im.referrerPolicy = "no-referrer"; im.loading = "lazy";
      im.onload = function () { fb.hidden = true; }; im.onerror = function () { im.remove(); };
      im.src = item.logo; box.appendChild(im);
    }
    return box;
  }

  inputs.forEach(function (input) {
    if (input.dataset.sgInit) return; input.dataset.sgInit = "1";
    var kind = input.dataset.suggest, form = input.form;
    var plain = kind === "skill" || kind === "city", multi = input.hasAttribute("data-multi");
    function token() { return multi ? input.value.split(",").pop().trim() : input.value.trim(); }
    var hidden = form && form.querySelector("input[name=logo_url]");
    var host = input.closest("label") || input.parentNode; host.classList.add("sg-host");
    var menu = document.createElement("div"); menu.className = "sg-menu"; menu.hidden = true; host.appendChild(menu);
    var chosen = "", items = [], idx = -1, timer = null, seq = 0, preview = null;

    function showPreview(item) {
      if (preview) { preview.remove(); preview = null; }
      if (plain || !item) return;
      preview = logoEl(item, "sg-logo sg-pre"); host.appendChild(preview); input.classList.add("has-logo");
    }
    if (!plain && hidden && hidden.value) { showPreview({ name: input.value, logo: hidden.value }); }
    function close() { menu.hidden = true; idx = -1; }
    function pick(i) {
      var it = items[i]; if (!it) return;
      var val = (kind === "city" && input.dataset.part === "first") ? it.name.split(",")[0] : it.name;
      if (multi) { var parts = input.value.split(","); parts.pop(); parts.push(" " + val); input.value = parts.join(",").replace(/^\s+/, "") + ", "; chosen = input.value; }
      else { input.value = val; chosen = val; }
      if (hidden && !plain) hidden.value = it.logo || "";
      if (!plain) showPreview(it); else input.dispatchEvent(new Event("input", { bubbles: true }));
      close(); input.focus();
    }
    function render() {
      menu.innerHTML = "";
      if (!items.length) { close(); return; }
      items.forEach(function (it, i) {
        var b = document.createElement("button"); b.type = "button"; b.className = "sg-item" + (i === idx ? " on" : "");
        if (!plain) b.appendChild(logoEl(it));
        var t = document.createElement("span"); t.className = "sg-txt";
        var n = document.createElement("b"); n.textContent = it.name; t.appendChild(n);
        if (it.sub) { var s = document.createElement("small"); s.textContent = it.sub; t.appendChild(s); }
        b.appendChild(t);
        b.addEventListener("mousedown", function (e) { e.preventDefault(); pick(i); });
        menu.appendChild(b);
      });
      menu.hidden = false;
    }
    function fetchNow() {
      var q = token(), my = ++seq;
      if (kind === "city" && q.length < 1) { items = []; render(); return; }
      if (!plain && q.length < 2) { items = []; render(); return; }
      var extra = input.hasAttribute("data-all") ? "&all=1" : "";
      fetch(base + kind + "/?q=" + encodeURIComponent(q) + extra, { credentials: "same-origin" })
        .then(function (r) { return r.json(); })
        .then(function (d) { if (my !== seq) return; items = d.items || []; idx = -1; render(); })
        .catch(function () {});
    }
    input.addEventListener("input", function () {
      if (input.value !== chosen) { if (hidden && !plain) hidden.value = ""; showPreview(null); input.classList.remove("has-logo"); }
      clearTimeout(timer); timer = setTimeout(fetchNow, 220);
    });
    input.addEventListener("focus", function () { if (kind === "skill" && !multi) fetchNow(); });
    input.addEventListener("keydown", function (e) {
      if (menu.hidden) return;
      if (e.key === "ArrowDown") { e.preventDefault(); idx = Math.min(items.length - 1, idx + 1); render(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); idx = Math.max(0, idx - 1); render(); }
      else if (e.key === "Enter" && idx >= 0) { e.preventDefault(); pick(idx); }
      else if (e.key === "Escape") close();
    });
    input.addEventListener("blur", function () { setTimeout(close, 120); });
  });
  }
  run(); (window.ProInit = window.ProInit || {}).suggest = run;
})();
