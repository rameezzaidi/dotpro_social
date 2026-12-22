/* ProNet identity verification: random head-turn liveness check.
   - Records a short video of the user following a server-chosen random sequence.
   - If MediaPipe Face Landmarker loads, each step is confirmed automatically from real head pose.
   - If it cannot load (offline, blocked), the check still records and a human reviewer decides.
   The client result is only a hint; the reviewer and the single-use server challenge are the real gates. */
(function () {
  const cfg = JSON.parse(document.getElementById("v-cfg").textContent);
  const T = document.getElementById("v-i18n").dataset;
  const $ = (id) => document.getElementById(id);
  const video = $("v-video"), canvas = $("v-canvas"), instr = $("v-instr"), arrow = $("v-arrow"), msg = $("v-msg");
  const dots = [...$("v-dots").children], btnCam = $("v-cam"), btnGo = $("v-go");
  const ARROWS = { straight: "●", left: "←", right: "→", up: "↑", down: "↓" };
  const WASM = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm";
  const LIB = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/vision_bundle.mjs";
  const MODEL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let stream, landmarker = null, assisted = false, maxFaces = 0;

  async function loadLandmarker() {
    try {
      const mod = await Promise.race([import(LIB), sleep(12000).then(() => { throw new Error("timeout"); })]);
      const fileset = await mod.FilesetResolver.forVisionTasks(WASM);
      landmarker = await mod.FaceLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: MODEL, delegate: "CPU" }, runningMode: "VIDEO", numFaces: 2,
      });
      assisted = true;
    } catch (e) { landmarker = null; assisted = false; }
  }

  btnCam.addEventListener("click", async () => {
    btnCam.disabled = true;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
    } catch (e) { msg.textContent = T.camDenied; btnCam.disabled = false; return; }
    video.srcObject = stream;
    await video.play().catch(() => {});
    instr.textContent = T.loading;
    await loadLandmarker();
    instr.textContent = T.ready;
    msg.textContent = assisted ? "" : T.assistOff;
    btnGo.disabled = false;
  });

  // ---- head pose from the face mesh (raw, un-mirrored coordinates) ----
  function pose(lm) {
    const L = lm[234], R = lm[454], N = lm[1], F = lm[10], C = lm[152];
    const yaw = (N.x - (L.x + R.x) / 2) / Math.max(0.001, R.x - L.x);   // >0: user turned to THEIR left
    const pitch = (N.y - F.y) / Math.max(0.001, C.y - F.y);              // smaller: looking up
    return { yaw, pitch, width: R.x - L.x, cx: (L.x + R.x) / 2 };
  }

  function detect() {
    if (!landmarker || video.readyState < 2) return null;
    const res = landmarker.detectForVideo(video, performance.now());
    maxFaces = Math.max(maxFaces, res.faceLandmarks.length);
    if (res.faceLandmarks.length !== 1) return { multi: res.faceLandmarks.length > 1, none: res.faceLandmarks.length === 0 };
    return pose(res.faceLandmarks[0]);
  }

  function snapshot() {
    return new Promise((resolve) => {
      canvas.width = video.videoWidth || 640; canvas.height = video.videoHeight || 480;
      canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
      canvas.toBlob((b) => resolve(b), "image/jpeg", 0.9);
    });
  }

  async function runStep(step, base) {
    instr.textContent = T[step]; arrow.textContent = ARROWS[step]; arrow.dataset.dir = step;
    const t0 = performance.now(), limit = assisted ? 14000 : 4500;
    let ok = 0, confirmed = false, sample = null;
    while (performance.now() - t0 < limit) {
      await sleep(80);
      if (!assisted) continue;
      const p = detect();
      if (!p) continue;
      if (p.multi) { instr.textContent = T.multi; ok = 0; continue; }
      if (p.none) { ok = 0; continue; }
      let hit;
      if (step === "straight") hit = Math.abs(p.yaw) < 0.07 && Math.abs(p.cx - 0.5) < 0.18 && p.width > 0.22;
      else if (step === "left") hit = p.yaw - base.yaw > 0.12;
      else if (step === "right") hit = base.yaw - p.yaw > 0.12;
      else if (step === "up") hit = base.pitch - p.pitch > 0.045;
      else hit = p.pitch - base.pitch > 0.045;
      ok = hit ? ok + 1 : 0;
      if (step === "straight") sample = p;
      if (ok >= 5) { confirmed = true; break; }
    }
    if (!assisted) await sleep(500);
    return { confirmed, ms: Math.round(performance.now() - t0), sample };
  }

  btnGo.addEventListener("click", async () => {
    btnGo.disabled = true; btnCam.disabled = true;
    const mime = ["video/webm;codecs=vp8", "video/webm", "video/mp4"].find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
    const chunks = [], rec = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: 900000 } : {});
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    const started = performance.now();
    rec.start(500);
    const results = []; let base = { yaw: 0, pitch: 0.55 }, selfie = null;
    for (let i = 0; i < cfg.steps.length; i++) {
      const step = cfg.steps[i];
      const r = await runStep(step, base);
      if (step === "straight") {
        if (r.sample) base = { yaw: r.sample.yaw, pitch: r.sample.pitch };
        selfie = await snapshot();
      }
      results.push({ step, confirmed: r.confirmed, ms: r.ms });
      dots[i].className = r.confirmed || !assisted ? "ok" : "miss";
      if (assisted && r.confirmed) { arrow.textContent = "✓"; instr.textContent = T.hold; await sleep(450); }
      arrow.textContent = ""; await sleep(250);
    }
    await sleep(400);
    const duration = Math.round(performance.now() - started);
    await new Promise((res) => { rec.onstop = res; rec.stop(); });
    stream.getTracks().forEach((t) => t.stop());
    instr.textContent = T.uploading; msg.textContent = T.done;
    const blob = new Blob(chunks, { type: rec.mimeType || mime || "video/webm" });
    const fd = new FormData();
    fd.append("token", cfg.token);
    fd.append("video", blob, "check." + (blob.type.includes("mp4") ? "mp4" : "webm"));
    fd.append("selfie", selfie || (await snapshot()), "selfie.jpg");
    fd.append("meta", JSON.stringify({ steps: results, assisted, duration_ms: duration, max_faces: maxFaces, ua: navigator.userAgent.slice(0, 160) }));
    try {
      const csrf = document.cookie.split("; ").find((c) => c.startsWith("csrftoken="));
      const resp = await fetch(cfg.post, { method: "POST", body: fd, headers: { "X-CSRFToken": csrf ? csrf.split("=")[1] : "" }, credentials: "same-origin" });
      const data = await resp.json();
      if (data.ok) { location.href = data.redirect; return; }
      msg.textContent = data.error || T.fail;
    } catch (e) { msg.textContent = T.fail; }
    btnGo.textContent = "↻"; btnGo.disabled = false; btnGo.onclick = () => location.reload();
  });
})();
