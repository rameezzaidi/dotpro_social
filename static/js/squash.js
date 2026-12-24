/* Shrink big photos in the browser before they are uploaded (phones take 4-10 MB pictures; Vercel accepts about 4.5 MB per request). */
(function () {
  if (window.__pnSquash) return; window.__pnSquash = true;
  var MAX = 1600, LIMIT = 600 * 1024;
  function squash(file) {
    return new Promise(function (resolve) {
      if (!/^image\/(jpeg|webp)$/.test(file.type) || file.size < LIMIT) return resolve(file);
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        URL.revokeObjectURL(url);
        var w = img.naturalWidth, h = img.naturalHeight, k = Math.min(1, MAX / Math.max(w, h));
        var c = document.createElement("canvas"); c.width = Math.round(w * k); c.height = Math.round(h * k);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);   // the browser applies the photo's rotation when drawing
        c.toBlob(function (b) {
          if (!b || b.size >= file.size) return resolve(file);
          resolve(new File([b], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg", lastModified: Date.now() }));
        }, "image/jpeg", 0.82);
      };
      img.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  }
  document.addEventListener("change", function (e) {
    var inp = e.target;
    if (!inp || inp.tagName !== "INPUT" || inp.type !== "file" || inp.dataset.squashed || !inp.files || !inp.files.length || !window.DataTransfer) return;
    var files = [].slice.call(inp.files);
    if (!files.some(function (f) { return /^image\//.test(f.type) && f.size >= LIMIT; })) return;
    Promise.all(files.map(squash)).then(function (out) {
      var dt = new DataTransfer(); out.forEach(function (f) { dt.items.add(f); });
      inp.dataset.squashed = "1"; inp.files = dt.files;
      inp.dispatchEvent(new Event("change", { bubbles: true }));      // previews update with the smaller file
      setTimeout(function () { delete inp.dataset.squashed; }, 50);
    });
  }, true);
})();
