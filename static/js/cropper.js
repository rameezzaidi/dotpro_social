/* Crop before upload. Any <input type="file" data-crop="4:1" data-crop-w="1600"> opens a small editor:
   drag the picture, zoom with the slider or mouse wheel, then "Use this crop". The cropped JPEG replaces the chosen file.
   No third-party library. Must load before squash.js. */
(function () {
  if (window.__pnCrop) return; window.__pnCrop = true;
  var T = window.PRO_TEXT || {};
  function tx(k, d) { return T[k] || d; }

  function open(inp, file) {
    var ar = (inp.dataset.crop || "1:1").split(":"), ratio = (+ar[0] || 1) / (+ar[1] || 1), outW = +inp.dataset.cropW || 1200, outH = Math.round(outW / ratio);
    var url = URL.createObjectURL(file), img = new Image();
    img.onerror = function () { URL.revokeObjectURL(url); };      // not a picture the browser can read: keep the file as it is
    img.onload = function () {
      var ov = document.createElement("div"); ov.className = "crop-ov";
      var box = document.createElement("div"); box.className = "crop-box";
      var title = document.createElement("h3"); title.textContent = tx("cropTitle", "Adjust your picture");
      var hint = document.createElement("p"); hint.className = "muted xs"; hint.textContent = tx("cropHint", "Drag to move. Use the slider to zoom.");
      var stage = document.createElement("div"); stage.className = "crop-stage";
      var pic = document.createElement("img"); pic.src = url; pic.draggable = false; stage.appendChild(pic);
      var zoomRow = document.createElement("label"); zoomRow.className = "crop-zoom"; zoomRow.appendChild(document.createTextNode(tx("cropZoom", "Zoom") + " "));
      var rng = document.createElement("input"); rng.type = "range"; rng.min = 1; rng.max = 4; rng.step = 0.01; rng.value = 1; zoomRow.appendChild(rng);
      var acts = document.createElement("div"); acts.className = "crop-acts";
      function btn(t, c) { var b = document.createElement("button"); b.type = "button"; b.className = "btn " + c; b.textContent = t; return b; }
      var bOk = btn(tx("cropApply", "Use this crop"), "btn-primary"), bOrig = btn(tx("cropOriginal", "Use the whole picture"), "btn-outline"), bNo = btn(tx("cropCancel", "Cancel"), "btn-ghost");
      acts.appendChild(bNo); acts.appendChild(bOrig); acts.appendChild(bOk);
      [title, hint, stage, zoomRow, acts].forEach(function (n) { box.appendChild(n); }); ov.appendChild(box); document.body.appendChild(ov);
      document.body.classList.add("crop-open");

      var VW = 0, VH = 0, iw = img.naturalWidth, ih = img.naturalHeight, minS = 1, zoom = 1, ox = 0, oy = 0;
      function scale() { return minS * zoom; }
      function clamp() { var s = scale(); ox = Math.min(0, Math.max(VW - iw * s, ox)); oy = Math.min(0, Math.max(VH - ih * s, oy)); }
      function paint() { var s = scale(); pic.style.width = iw * s + "px"; pic.style.height = ih * s + "px"; pic.style.transform = "translate(" + ox + "px," + oy + "px)"; }
      function layout() {
        VW = stage.clientWidth; VH = Math.round(VW / ratio); if (VH > 360) { VH = 360; VW = Math.round(VH * ratio); }
        stage.style.height = VH + "px"; stage.style.width = VW + "px";
        minS = Math.max(VW / iw, VH / ih); ox = (VW - iw * scale()) / 2; oy = (VH - ih * scale()) / 2; clamp(); paint();
      }
      layout();
      function setZoom(z) {
        z = Math.min(4, Math.max(1, z)); var cx = (VW / 2 - ox) / scale(), cy = (VH / 2 - oy) / scale();
        zoom = z; ox = VW / 2 - cx * scale(); oy = VH / 2 - cy * scale(); clamp(); paint(); rng.value = z;
      }
      rng.addEventListener("input", function () { setZoom(+rng.value); });
      stage.addEventListener("wheel", function (e) { e.preventDefault(); setZoom(zoom + (e.deltaY < 0 ? 0.12 : -0.12)); }, { passive: false });
      var drag = null;
      stage.addEventListener("pointerdown", function (e) { drag = { x: e.clientX, y: e.clientY, ox: ox, oy: oy }; stage.setPointerCapture(e.pointerId); stage.classList.add("grab"); });
      stage.addEventListener("pointermove", function (e) { if (!drag) return; ox = drag.ox + e.clientX - drag.x; oy = drag.oy + e.clientY - drag.y; clamp(); paint(); });
      function end() { drag = null; stage.classList.remove("grab"); }
      stage.addEventListener("pointerup", end); stage.addEventListener("pointercancel", end);

      function close() { document.body.classList.remove("crop-open"); ov.remove(); URL.revokeObjectURL(url); document.removeEventListener("keydown", key); }
      function key(e) { if (e.key === "Escape") cancel(); }
      document.addEventListener("keydown", key);
      function put(f) {
        var dt = new DataTransfer(); dt.items.add(f); inp.dataset.cropDone = "1"; inp.files = dt.files;
        inp.dispatchEvent(new Event("change", { bubbles: true })); setTimeout(function () { delete inp.dataset.cropDone; }, 60);
      }
      function cancel() { inp.value = ""; close(); }
      bNo.addEventListener("click", cancel);
      bOrig.addEventListener("click", function () { inp.dataset.cropDone = "1"; close(); inp.dispatchEvent(new Event("change", { bubbles: true })); setTimeout(function () { delete inp.dataset.cropDone; }, 60); });
      bOk.addEventListener("click", function () {
        var s = scale(), c = document.createElement("canvas"); c.width = outW; c.height = outH;
        var g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, outW, outH); g.imageSmoothingQuality = "high";
        g.drawImage(img, -ox / s, -oy / s, VW / s, VH / s, 0, 0, outW, outH);
        c.toBlob(function (b) {
          if (!b) { cancel(); return; }
          var f = new File([b], (file.name.replace(/\.\w+$/, "") || "picture") + ".jpg", { type: "image/jpeg", lastModified: Date.now() });
          close(); put(f);
        }, "image/jpeg", 0.88);
      });
    };
    img.src = url;
  }

  document.addEventListener("change", function (e) {
    var inp = e.target;
    if (!inp || inp.tagName !== "INPUT" || inp.type !== "file" || !inp.dataset.crop) return;
    if (inp.dataset.cropDone) return;                     // our own change event after cropping: let it through
    var f = inp.files && inp.files[0];
    if (!f || !/^image\//.test(f.type) || !window.DataTransfer) return;
    e.stopImmediatePropagation();                         // squash.js and previews wait until the crop is done
    open(inp, f);
  }, true);
})();
