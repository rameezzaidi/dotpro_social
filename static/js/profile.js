/* Premium profile: count-up numbers, reveal-on-scroll, soft parallax on the banner. */
(function () {
  function run() {
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var nums = document.querySelectorAll("[data-count]");
  function count(el) {
    var to = parseInt(el.dataset.count, 10) || 0;
    if (reduce || to === 0) { el.textContent = to; return; }
    var t0 = null, dur = 900 + Math.min(to, 100) * 6;
    function step(t) {
      if (!t0) t0 = t;
      var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(to * e);
      if (p < 1) requestAnimationFrame(step);
    }
    el.textContent = "0"; requestAnimationFrame(step);
  }
  nums.forEach(count);
  var items = document.querySelectorAll(".reveal");
  if (reduce || !("IntersectionObserver" in window)) return;
  document.documentElement.classList.add("rv");
  var delay = 0;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (en) {
      if (!en.isIntersecting) return;
      var el = en.target; el.style.transitionDelay = Math.min(delay, 240) + "ms"; delay += 70;
      setTimeout(function () { delay = Math.max(0, delay - 70); }, 400);
      el.classList.add("in"); io.unobserve(el);
    });
  }, { threshold: 0.08, rootMargin: "0px 0px -30px 0px" });
  items.forEach(function (el) { io.observe(el); });
  var banner = document.querySelector(".profile-head .banner");
  if (window.__pnParallax) { window.removeEventListener("scroll", window.__pnParallax); window.__pnParallax = null; }
  if (banner) window.addEventListener("scroll", window.__pnParallax = function () { var y = Math.min(window.scrollY, 300); banner.style.setProperty("--py", (y * 0.25) + "px"); }, { passive: true });
  }
  run(); (window.ProInit = window.ProInit || {}).profile = run;
})();
