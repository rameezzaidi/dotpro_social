/* Unique video views + Reels player. A view counts after 2 seconds of playback, once per member. */
(function () {
  var tok = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  var seen = {};
  try { seen = JSON.parse(sessionStorage.getItem("pn_views") || "{}"); } catch (e) {}
  function count(v) {
    var id = v.dataset.mid; if (!id || seen[id]) return; seen[id] = 1;
    try { sessionStorage.setItem("pn_views", JSON.stringify(seen)); } catch (e) {}
    fetch(v.dataset.viewUrl || "/media/" + id + "/view/", { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": tok, "X-Requested-With": "XMLHttpRequest" } })
      .then(function (r) { return r.json(); }).then(function (d) {
        document.querySelectorAll('[data-views="' + id + '"]').forEach(function (n) { n.textContent = d.views; });
      }).catch(function () {});
  }
  function run() {
  document.querySelectorAll("video[data-mid]").forEach(function (v) {
    if (v.dataset.pnInit) return; v.dataset.pnInit = "1";
    v.addEventListener("timeupdate", function () { if (v.currentTime >= 2) count(v); });
  });

  // Reels: autoplay the one in view, pause others, tap to pause, sound toggle
  var wrap = document.getElementById("reels");
  if (!wrap) return;
  var muted = true;
  var reels = wrap.querySelectorAll(".reel");
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (en) {
      var v = en.target.querySelector("video"); if (!v) return;
      if (en.isIntersecting && en.intersectionRatio > 0.6) { v.muted = muted; var p = v.play(); if (p && p.catch) p.catch(function () {}); }
      else { v.pause(); }
    });
  }, { threshold: [0, 0.6, 1] });
  reels.forEach(function (r) {
    io.observe(r);
    var v = r.querySelector("video"); if (!v) return;
    v.addEventListener("click", function () { if (v.paused) v.play(); else v.pause(); r.classList.toggle("paused", v.paused); });
    var bar = r.querySelector(".reel-bar i");
    v.addEventListener("timeupdate", function () { if (bar && v.duration) bar.style.width = (100 * v.currentTime / v.duration) + "%"; });
    var snd = r.querySelector(".js-sound");
    if (snd) snd.addEventListener("click", function () {
      muted = !muted; reels.forEach(function (x) { var y = x.querySelector("video"); if (y) y.muted = muted; var b = x.querySelector(".js-sound"); if (b) b.classList.toggle("on", !muted); });
    });
    var like = r.querySelector(".js-like");
    if (like) like.addEventListener("click", function () {
      fetch(like.dataset.url, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": tok, "X-Requested-With": "XMLHttpRequest" } })
        .then(function (x) { return x.json(); }).then(function (d) { like.classList.toggle("on", d.liked); like.querySelector("b").textContent = d.count; }).catch(function () {});
    });
  });
  var st = wrap.querySelector(".reel");
  if (st) st.scrollIntoView();
  }
  run(); (window.ProInit = window.ProInit || {}).media = run;
})();
