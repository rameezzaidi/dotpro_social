/* ProNet rich text editor. Turns every <textarea data-rich> into a small WYSIWYG editor and keeps the textarea
   in sync with clean HTML. The server sanitizes again, so this is a convenience, not a security boundary. */
(function () {
  function run() {
  var areas = document.querySelectorAll("textarea[data-rich]:not([data-rte-init])");
  if (!areas.length) return;
  try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (e) {}
  var T = window.PRO_TEXT || {};
  var L = {
    bold: T.edBold || "Bold", italic: T.edItalic || "Italic", underline: T.edUnderline || "Underline", heading: T.edHeading || "Heading",
    ul: T.edUl || "Bullet list", ol: T.edOl || "Numbered list", quote: T.edQuote || "Quote", link: T.edLink || "Link",
    emoji: T.edEmoji || "Emoji", clear: T.edClear || "Clear formatting", url: T.edUrl || "Paste or type a link", add: T.edAdd || "Add", of: T.edOf || "characters",
    undo: T.edUndo || "Undo", redo: T.edRedo || "Redo", strike: T.edStrike || "Strikethrough", code: T.edCode || "Code", hr: T.edHr || "Divider",
    image: T.edImage || "Insert image", full: T.edFull || "Focus mode", words: T.edWords || "words", minRead: T.edMinRead || "min read",
    h2: T.edH2 || "Big heading", h3: T.edH3 || "Small heading", restored: T.edRestored || "Restored your unsaved draft", uploading: T.edUploading || "Uploading image...",
    imgFail: T.edImgFail || "Could not upload this image."
  };
  var EMOJI = "😀 😁 😂 🤣 😊 😍 😎 🤔 😢 😡 👍 👎 👏 🙌 🙏 💪 🔥 ✨ 🎉 💯 ❤️ 💙 ✅ ❌ ⭐ 🚀 💡 📌 📎 📅 📈 🤝 👋 ☕ 🌟 🎯 📢 💼 🎓 🏆".split(" ");
  var ICONS = {
    bold: '<path d="M7 5h6a3.5 3.5 0 0 1 0 7H7zM7 12h7a3.5 3.5 0 0 1 0 7H7z"/>',
    italic: '<path d="M19 4h-9M14 20H5M15 4 9 20"/>',
    underline: '<path d="M6 4v7a6 6 0 0 0 12 0V4M4 21h16"/>',
    heading: '<path d="M5 4v16M19 4v16M5 12h14"/>',
    ul: '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    ol: '<path d="M10 6h10M10 12h10M10 18h10M4 5l1.5-1v4M3.5 14h3l-3 3h3"/>',
    quote: '<path d="M5 17c0-4 1-7 4-9M13 17c0-4 1-7 4-9"/><path d="M4 17h5v-4H4zM12 17h5v-4h-5z"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/>',
    emoji: '<circle cx="12" cy="12" r="9"/><path d="M8.5 14.5a4 4 0 0 0 7 0M9 9.5h.01M15 9.5h.01"/>',
    clear: '<path d="M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13M4 4l16 16"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    strike: '<path d="M4 12h16M8 6.5C8.5 5 10 4 12 4c2.5 0 4 1.3 4 3M8 17c.5 1.8 2 3 4 3 2.7 0 4-1.4 4-3"/>',
    code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/>',
    hr: '<path d="M3 12h18M8 6h8M8 18h8"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="m21 16-5-5-9 9"/>',
    expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'
  };
  var esc = function (s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); };
  function plainToHtml(t) {
    if (!t.trim()) return "";
    return t.trim().split(/\n\s*\n/).map(function (p) { return "<p>" + esc(p).replace(/\n/g, "<br>") + "</p>"; }).join("");
  }
  function svg(name) { return '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">' + ICONS[name] + "</svg>"; }

  areas.forEach(function (ta) {
    ta.setAttribute("data-rte-init", "1");
    var max = parseInt(ta.dataset.max || "0", 10);
    var article = ta.dataset.rich === "article";
    var draftKey = ta.dataset.draft ? "pn_draft_" + ta.dataset.draft : "";
    var wrap = document.createElement("div"); wrap.className = "rte" + (article ? " rte-article" : "");
    var bar = document.createElement("div"); bar.className = "rte-bar";
    var area = document.createElement("div"); area.className = "rte-area"; area.contentEditable = "true"; area.setAttribute("role", "textbox"); area.setAttribute("aria-multiline", "true"); area.dir = "auto";
    var rows = parseInt(ta.getAttribute("rows") || "4", 10); area.style.minHeight = Math.max(2.4, rows * 1.55) + "em";
    if (ta.placeholder) area.dataset.placeholder = ta.placeholder;
    var foot = document.createElement("div"); foot.className = "rte-foot";
    var count = document.createElement("span"); foot.appendChild(count);
    var pop = document.createElement("div"); pop.className = "rte-pop"; pop.hidden = true;
    wrap.appendChild(bar); wrap.appendChild(area); wrap.appendChild(foot); wrap.appendChild(pop);
    var host = ta.closest("label") || ta; host.insertAdjacentElement("afterend", wrap);   // outside <label>, so clicks never hit a toolbar button
    ta.style.display = "none"; ta.removeAttribute("required"); ta.removeAttribute("autofocus");
    area.innerHTML = /<\/?(p|br|strong|em|u|s|ul|ol|li|blockquote|h2|h3|a|code|pre|hr|img)\b/i.test(ta.value) ? ta.value : plainToHtml(ta.value);

    if (!area.innerHTML.trim()) area.innerHTML = "<p><br></p>";   // first line is a real paragraph
    var saved = null;
    function saveSel() { var s = getSelection(); if (s.rangeCount && area.contains(s.anchorNode)) saved = s.getRangeAt(0).cloneRange(); }
    function restoreSel() { area.focus(); if (saved) { var s = getSelection(); s.removeAllRanges(); s.addRange(saved); } }
    function plainLen() { return (area.innerText || "").replace(/\n+$/, "").length; }
    function sync() {
      var empty = !area.textContent.trim();
      area.classList.toggle("is-empty", empty);
      ta.value = empty ? "" : area.innerHTML;
      var n = plainLen();
      if (article) {
        var w = (area.innerText || "").trim().split(/\s+/).filter(Boolean).length;
        count.textContent = w + " " + L.words + " · " + Math.max(1, Math.round(w / 210)) + " " + L.minRead;
      } else count.textContent = max ? n + " / " + max : n + " " + L.of;
      if (draftKey) { try { if (empty) localStorage.removeItem(draftKey); else localStorage.setItem(draftKey, area.innerHTML); } catch (e) {} }
      count.classList.toggle("over", !!max && n > max);
    }
    function cmd(c, v) { restoreSel(); document.execCommand(c, false, v || null); sync(); state(); }
    function state() {
      bar.querySelectorAll("[data-state]").forEach(function (b) {
        var on = false; try { on = document.queryCommandState(b.dataset.state); } catch (e) {}
        b.classList.toggle("on", on);
      });
    }
    function btn(name, title, fn, stateCmd) {
      var b = document.createElement("button"); b.type = "button"; b.className = "rte-btn"; b.title = title; b.setAttribute("aria-label", title); b.innerHTML = svg(name);
      if (stateCmd) b.dataset.state = stateCmd;
      b.addEventListener("mousedown", function (e) { e.preventDefault(); saveSel(); });   // keep the selection in the editor
      b.addEventListener("click", function (e) { e.preventDefault(); fn(b); });
      bar.appendChild(b); return b;
    }
    function tbtn(label, title, fn, stateCmd) {
      var b = btn("bold", title, fn, stateCmd); b.innerHTML = "<b class='rte-t'>" + label + "</b>"; b.classList.add("rte-text"); return b;
    }
    function sep() { var s = document.createElement("span"); s.className = "rte-sep"; bar.appendChild(s); }
    function closePop() { pop.hidden = true; pop.innerHTML = ""; }
    function openPop(anchor, build) {
      if (!pop.hidden && pop.dataset.for === anchor.title) { closePop(); return; }
      pop.innerHTML = ""; pop.dataset.for = anchor.title; build(pop); pop.hidden = false;
      pop.style.insetInlineStart = Math.max(0, anchor.offsetLeft - 6) + "px";
    }

    btn("undo", L.undo, function () { cmd("undo"); });
    btn("redo", L.redo, function () { cmd("redo"); });
    sep();
    btn("bold", L.bold, function () { cmd("bold"); }, "bold");
    btn("italic", L.italic, function () { cmd("italic"); }, "italic");
    btn("underline", L.underline, function () { cmd("underline"); }, "underline");
    btn("strike", L.strike, function () { cmd("strikeThrough"); }, "strikeThrough");
    sep();
    function toggleBlock(tag) { restoreSel(); var cur = (document.queryCommandValue("formatBlock") || "").toLowerCase().replace(/[<>]/g, ""); cmd("formatBlock", cur === tag ? "p" : tag); }
    if (article) {
      tbtn("H2", L.h2, function () { toggleBlock("h2"); });
      tbtn("H3", L.h3, function () { toggleBlock("h3"); });
    } else btn("heading", L.heading, function () { toggleBlock("h3"); });
    btn("ul", L.ul, function () { cmd("insertUnorderedList"); }, "insertUnorderedList");
    btn("ol", L.ol, function () { cmd("insertOrderedList"); }, "insertOrderedList");
    btn("quote", L.quote, function () { toggleBlock("blockquote"); });
    btn("code", L.code, function () { toggleBlock("pre"); });
    if (article) btn("hr", L.hr, function () { restoreSel(); document.execCommand("insertHorizontalRule"); sync(); });
    sep();
    btn("link", L.link, function (b) {
      openPop(b, function (p) {
        var inp = document.createElement("input"); inp.type = "url"; inp.placeholder = L.url; inp.className = "rte-url";
        var ok = document.createElement("button"); ok.type = "button"; ok.className = "btn btn-primary btn-sm"; ok.textContent = L.add;
        function go() {
          var u = inp.value.trim(); if (!u) { closePop(); return; }
          if (!/^(https?:\/\/|mailto:|tel:)/i.test(u)) u = "https://" + u;
          closePop(); restoreSel();
          var sel = getSelection();
          if (sel.isCollapsed) document.execCommand("insertHTML", false, '<a href="' + esc(u).replace(/"/g, "&quot;") + '">' + esc(u) + "</a>&nbsp;");
          else document.execCommand("createLink", false, u);
          sync();
        }
        ok.addEventListener("click", go);
        inp.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); go(); } if (e.key === "Escape") closePop(); });
        p.appendChild(inp); p.appendChild(ok); setTimeout(function () { inp.focus(); }, 0);
      });
    });
    btn("emoji", L.emoji, function (b) {
      openPop(b, function (p) {
        p.classList.add("emoji"); var g = document.createElement("div"); g.className = "rte-emoji";
        EMOJI.forEach(function (e) {
          var x = document.createElement("button"); x.type = "button"; x.textContent = e;
          x.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
          x.addEventListener("click", function () { restoreSel(); document.execCommand("insertText", false, e); sync(); closePop(); });
          g.appendChild(x);
        });
        p.appendChild(g);
      });
    });
    // Voice typing (Web Speech API): bolo, text editor mein likha jata hai. Urdu / English / Hindi / Arabic. Browser support na ho to button nahi aata.
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      var LANGS = [["ur-PK", "اردو"], ["en-US", "EN"], ["hi-IN", "हिं"], ["ar-SA", "عربي"]];
      var htmlLang = (document.documentElement.lang || "en").slice(0, 2);
      var cur = ({ ur: "ur-PK", ar: "ar-SA", hi: "hi-IN" })[htmlLang] || "en-US", rec = null;
      sep();
      var langBtn = document.createElement("button"); langBtn.type = "button"; langBtn.className = "rte-lang"; langBtn.title = T.voiceLang || "Voice language";
      function langLabel() { for (var i = 0; i < LANGS.length; i++) if (LANGS[i][0] === cur) return LANGS[i][1]; return "EN"; }
      langBtn.textContent = langLabel();
      langBtn.addEventListener("mousedown", function (e) { e.preventDefault(); });
      langBtn.addEventListener("click", function () {
        var i = 0; for (; i < LANGS.length; i++) if (LANGS[i][0] === cur) break;
        cur = LANGS[(i + 1) % LANGS.length][0]; langBtn.textContent = langLabel();
        if (rec) { rec.stop(); }
      });
      var mic = btn("mic", T.voice || "Speak to type", function () {
        if (rec) { rec.stop(); return; }
        rec = new SR(); rec.lang = cur; rec.continuous = true; rec.interimResults = false;
        rec.onresult = function (ev) {
          for (var i = ev.resultIndex; i < ev.results.length; i++) if (ev.results[i].isFinal) { restoreSel(); document.execCommand("insertText", false, ev.results[i][0].transcript.trim() + " "); saveSel(); sync(); }
        };
        rec.onerror = function (ev) { if (ev.error === "not-allowed") ProUI.alert(T.voiceDenied || "Microphone permission is blocked. Allow it in the browser address bar and try again.", { kind: "info" }); };
        rec.onend = function () { rec = null; mic.classList.remove("rec"); };
        try { rec.start(); mic.classList.add("rec"); } catch (e) { rec = null; }
      });
      bar.insertBefore(langBtn, mic.nextSibling);
    }
    var upUrl = article && ta.form && ta.form.dataset.upload;
    function uploadImage(file) {
      if (!upUrl || !file || !/^image\//.test(file.type)) return;
      var fd = new FormData(); fd.append("image", file);
      var tokenEl = ta.form.querySelector("[name=csrfmiddlewaretoken]");
      foot.dataset.msg = L.uploading; foot.classList.add("busy");
      fetch(upUrl, { method: "POST", body: fd, credentials: "same-origin", headers: { "X-CSRFToken": tokenEl ? tokenEl.value : "" } })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          foot.classList.remove("busy");
          if (!d.ok) { ProUI.alert(d.error || L.imgFail, { kind: "info" }); return; }
          restoreSel(); document.execCommand("insertHTML", false, '<img src="' + d.url + '" alt=""><p><br></p>'); sync();
        }).catch(function () { foot.classList.remove("busy"); ProUI.alert(L.imgFail, { kind: "info" }); });
    }
    if (upUrl) {
      var pick = document.createElement("input"); pick.type = "file"; pick.accept = "image/jpeg,image/png,image/gif,image/webp"; pick.hidden = true; wrap.appendChild(pick);
      pick.addEventListener("change", function () { if (pick.files[0]) uploadImage(pick.files[0]); pick.value = ""; });
      btn("image", L.image, function () { pick.click(); });
      area.addEventListener("drop", function (e) { var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; if (f && /^image\//.test(f.type)) { e.preventDefault(); uploadImage(f); } });
    }
    sep();
    btn("expand", L.full, function (b) { wrap.classList.toggle("rte-full"); b.classList.toggle("on", wrap.classList.contains("rte-full")); document.documentElement.classList.toggle("rte-lock", wrap.classList.contains("rte-full")); area.focus(); });
    btn("clear", L.clear, function () { cmd("removeFormat"); restoreSel(); document.execCommand("formatBlock", false, "p"); sync(); });


    // @mention suggestions (only when the textarea has data-mentions="<url>")
    var mUrl = ta.dataset.mentions;
    if (mUrl) {
      var mp = document.createElement("div"); mp.className = "mn-pop"; mp.hidden = true; wrap.appendChild(mp);
      var mItems = [], mIdx = 0, mTimer = null, mRange = null;
      var mClose = function () { mp.hidden = true; mp.innerHTML = ""; mItems = []; };
      var mPick = function (it) {
        if (!mRange) return; var sel = getSelection(); sel.removeAllRanges(); sel.addRange(mRange);
        document.execCommand("insertText", false, "@" + it.slug + " "); mClose(); sync();
      };
      var mDraw = function () {
        mp.innerHTML = "";
        mItems.forEach(function (it, i) {
          var b = document.createElement("button"); b.type = "button"; b.className = "mn-item" + (i === mIdx ? " on" : "");
          var n = document.createElement("b"); n.textContent = it.name; var h = document.createElement("small"); h.textContent = it.headline || "";
          b.appendChild(n); b.appendChild(h);
          b.addEventListener("mousedown", function (e) { e.preventDefault(); mPick(it); });
          mp.appendChild(b);
        });
        mp.hidden = !mItems.length;
      };
      area.addEventListener("input", function () {
        var sel = getSelection(); if (!sel.rangeCount || !sel.isCollapsed) return mClose();
        var node = sel.anchorNode; if (!node || node.nodeType !== 3 || !area.contains(node)) return mClose();
        var before = node.textContent.slice(0, sel.anchorOffset);
        var m = /(^|\s)@([A-Za-z0-9_-]{1,30})$/.exec(before); if (!m) return mClose();
        var r = document.createRange(); r.setStart(node, sel.anchorOffset - m[2].length - 1); r.setEnd(node, sel.anchorOffset); mRange = r;
        var q = m[2]; clearTimeout(mTimer);
        mTimer = setTimeout(function () {
          fetch(mUrl + "?q=" + encodeURIComponent(q), { credentials: "same-origin" }).then(function (x) { return x.json(); }).then(function (d) {
            mItems = d.items || []; mIdx = 0; mDraw();
            var rect = r.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
            mp.style.top = (rect.bottom - wr.top + 4) + "px"; mp.style.insetInlineStart = Math.max(0, rect.left - wr.left) + "px";
          }).catch(mClose);
        }, 140);
      });
      area.addEventListener("keydown", function (e) {
        if (mp.hidden || !mItems.length) return;
        if (e.key === "ArrowDown") { e.preventDefault(); mIdx = (mIdx + 1) % mItems.length; mDraw(); }
        else if (e.key === "ArrowUp") { e.preventDefault(); mIdx = (mIdx - 1 + mItems.length) % mItems.length; mDraw(); }
        else if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); e.stopPropagation(); mPick(mItems[mIdx]); }
        else if (e.key === "Escape") { mClose(); }
      }, true);
      area.addEventListener("blur", function () { setTimeout(mClose, 150); });
    }

    area.addEventListener("input", sync);
    area.addEventListener("keyup", function () { saveSel(); state(); });
    area.addEventListener("mouseup", function () { saveSel(); state(); });
    area.addEventListener("blur", saveSel);
    area.addEventListener("paste", function (e) {            // paste as plain text: no foreign styles, no hidden markup
      e.preventDefault();
      var cd = e.clipboardData || window.clipboardData;
      var img = upUrl && cd.files && cd.files[0];
      if (img && /^image\//.test(img.type)) { uploadImage(img); return; }
      var t = cd.getData("text/plain");
      if (article && /\n/.test(t)) document.execCommand("insertHTML", false, plainToHtml(t)); else document.execCommand("insertText", false, t);
      sync();
    });
    function blockText() {
      var sel = getSelection(); if (!sel.rangeCount || !sel.isCollapsed) return null;
      var node = sel.anchorNode; if (!node || node.nodeType !== 3) return null;
      var block = node.parentNode; if (block.parentNode !== area || block.tagName !== "P") return null;
      if (block.textContent !== node.textContent || sel.anchorOffset !== node.textContent.length) return null;
      return { block: block, text: node.textContent };
    }
    function clearBlock(b) { b.innerHTML = "<br>"; var r = document.createRange(); r.setStart(b, 0); r.collapse(true); var s2 = getSelection(); s2.removeAllRanges(); s2.addRange(r); }
    area.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && wrap.classList.contains("rte-full")) { wrap.classList.remove("rte-full"); document.documentElement.classList.remove("rte-lock"); return; }
      if (e.key === " " && !e.ctrlKey && !e.metaKey) {                       // markdown shortcuts: "# " "## " "- " "1. " "> "
        var bt = blockText();
        if (bt) {
          var t = bt.text, did = true;
          if (t === "#") { clearBlock(bt.block); e.preventDefault(); document.execCommand("formatBlock", false, article ? "h2" : "h3"); }
          else if (t === "##" || t === "###") { clearBlock(bt.block); e.preventDefault(); document.execCommand("formatBlock", false, "h3"); }
          else if (t === "-" || t === "*") { clearBlock(bt.block); e.preventDefault(); document.execCommand("insertUnorderedList"); }
          else if (/^1[.)]$/.test(t)) { clearBlock(bt.block); e.preventDefault(); document.execCommand("insertOrderedList"); }
          else if (t === ">") { clearBlock(bt.block); e.preventDefault(); document.execCommand("formatBlock", false, "blockquote"); }
          else did = false;
          if (did) { sync(); state(); return; }
        }
      }
      if (e.key === "Enter" && article && !e.shiftKey) {                    // "---" + Enter makes a divider
        var bt2 = blockText();
        if (bt2 && bt2.text === "---") { e.preventDefault(); clearBlock(bt2.block); document.execCommand("insertHorizontalRule"); sync(); return; }
      }
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && ta.form) { e.preventDefault(); sync(); if (ta.form.requestSubmit) ta.form.requestSubmit(); else ta.form.submit(); }
    });
    document.addEventListener("click", function (e) { if (!pop.hidden && !wrap.contains(e.target)) closePop(); });
    if (ta.form) {
      ta.form.addEventListener("submit", sync, true);
      ta.form.addEventListener("reset", function () { setTimeout(function () { area.innerHTML = ""; sync(); }, 0); });
    }
    if (draftKey && !ta.value.trim()) {
      try {
        var old = localStorage.getItem(draftKey);
        if (old && old.replace(/<[^>]*>/g, "").trim()) { area.innerHTML = old; foot.dataset.msg = L.restored; foot.classList.add("busy"); setTimeout(function () { foot.classList.remove("busy"); }, 4000); }
      } catch (e) {}
    }
    if (draftKey && ta.form) ta.form.addEventListener("submit", function () { try { localStorage.removeItem(draftKey); } catch (e) {} });
    ta.addEventListener("rte:set", function (e) { area.innerHTML = plainToHtml(e.detail || ""); sync(); });   // other scripts can fill the editor
    sync();
  });
  }
  run(); (window.ProInit = window.ProInit || {}).editor = run;
})();
