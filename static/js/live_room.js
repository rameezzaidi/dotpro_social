/* ProNet live room: our own WebRTC (no Jitsi / third-party video service).
   Media goes browser-to-browser. Django only carries offers, answers, ICE candidates and chat (short polling).
   Host + approved speakers send audio/video; everyone else watches. Uses the "perfect negotiation" pattern. */
(function () {
  var root = document.getElementById("live-room");
  if (!root || root.dataset.ready) return;
  root.dataset.ready = "1";
  var base = root.dataset.base, csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  var T = JSON.parse(root.dataset.text || "{}");
  var $ = function (s) { return root.querySelector(s); };
  var grid = $(".lr-grid"), joinBox = $(".lr-join"), roomBox = $(".lr-room"), statusEl = $(".lr-status"),
      peopleEl = $(".lr-people"), chatLog = $(".lr-log"), chatForm = $(".lr-chat"), ctl = $(".lr-ctl");
  var cfg = null, me = null, local = null, camTrack = null, screenTrack = null, sharing = false;
  var peers = {}, tiles = {}, people = {}, sinceSig = 0, sinceChat = 0, timer = null, running = false, busy = false;
  var isHost = root.dataset.host === "1", audioOnly = false, pending = [];

  function api(path, data, method) {
    var opt = { method: method || "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" } };
    if (data !== undefined && opt.method !== "GET") opt.body = JSON.stringify(data);
    return fetch(base + path, opt).then(function (r) { return r.json().catch(function () { return { ok: false, error: T.error }; }); });
  }
  function say(t) { if (statusEl) statusEl.textContent = t || ""; }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }

  // ---------- tiles
  function tile(id, name) {
    if (tiles[id]) return tiles[id];
    var box = el("div", "lr-tile"), v = document.createElement("video");
    v.autoplay = true; v.playsInline = true; if (id === me.id) v.muted = true;
    var label = el("div", "lr-name", name || "");
    var wait = el("div", "lr-wait", "…");
    box.appendChild(v); box.appendChild(label); box.appendChild(wait); grid.appendChild(box);
    tiles[id] = { box: box, video: v, label: label, wait: wait, stream: new MediaStream() };
    v.srcObject = tiles[id].stream;
    layout();
    return tiles[id];
  }
  function dropTile(id) { var t = tiles[id]; if (!t) return; t.box.remove(); delete tiles[id]; layout(); }
  function layout() { var n = Object.keys(tiles).length; grid.dataset.n = Math.min(n, 4); }

  // ---------- media
  function constraints() {
    return { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
             video: audioOnly ? false : { width: { ideal: 640 }, height: { ideal: 360 }, frameRate: { ideal: 24, max: 30 } } };
  }
  function getLocal() {
    if (local) return Promise.resolve(local);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { say(T.noMedia); return Promise.reject(); }
    return navigator.mediaDevices.getUserMedia(constraints()).then(function (s) {
      local = s; camTrack = s.getVideoTracks()[0] || null;
      var t = tile(me.id, me.name); t.stream = s; t.video.srcObject = s; t.wait.hidden = true;
      return s;
    }, function () { say(T.denied); throw 0; });
  }
  function stopLocal() {
    if (local) local.getTracks().forEach(function (t) { t.stop(); });
    if (screenTrack) screenTrack.stop();
    local = camTrack = screenTrack = null; sharing = false;
    Object.keys(peers).forEach(function (id) { detachTracks(peers[id]); });
    dropTile(me.id);
  }
  function limit(sender) {
    try { var p = sender.getParameters(); if (!p.encodings || !p.encodings.length) p.encodings = [{}]; p.encodings[0].maxBitrate = sender.track && sender.track.kind === "audio" ? 48000 : 700000; sender.setParameters(p).catch(function () {}); } catch (e) {}
  }
  function attachTracks(p) {
    if (!local) return;
    p.pc.getTransceivers().forEach(function (tr) {
      var kind = tr.receiver && tr.receiver.track ? tr.receiver.track.kind : null; if (!kind) return;
      var tk = kind === "audio" ? local.getAudioTracks()[0] : (screenTrack || camTrack);
      if (!tk || tr.sender.track === tk) return;
      if (tr.direction !== "sendrecv") tr.direction = "sendrecv";
      tr.sender.replaceTrack(tk).then(function () { limit(tr.sender); });
    });
  }
  function detachTracks(p) {
    p.pc.getTransceivers().forEach(function (tr) {
      if (tr.sender && tr.sender.track) { tr.sender.replaceTrack(null).catch(function () {}); if (tr.direction === "sendrecv") tr.direction = "recvonly"; }
    });
  }

  // ---------- peer connections (perfect negotiation)
  function shouldConnect(id) {
    var o = people[id]; if (!o) return false;
    var mePub = me.role === "host" || me.role === "speaker", oPub = o.role === "host" || o.role === "speaker";
    return mePub || oPub;
  }
  function makePeer(id) {
    if (peers[id]) return peers[id];
    var pc = new RTCPeerConnection({ iceServers: cfg.ice });
    var p = { id: id, pc: pc, polite: me.id > id, making: false, ignore: false, queue: [], remoteSet: false };
    peers[id] = p;
    pc.onicecandidate = function (e) { if (e.candidate) api("rtc/signal/", { to: id, kind: "ice", payload: e.candidate.toJSON ? e.candidate.toJSON() : e.candidate }); };
    pc.ontrack = function (e) {
      var t = tile(id, (people[id] || {}).name); t.stream.addTrack(e.track); t.video.srcObject = t.stream;
      e.track.onunmute = function () { t.wait.hidden = true; t.video.play().catch(function () {}); };
      e.track.onended = function () { try { t.stream.removeTrack(e.track); } catch (x) {} };
      t.video.play().catch(function () {});
    };
    pc.onnegotiationneeded = function () {
      p.making = true;
      pc.setLocalDescription().then(function () { return api("rtc/signal/", { to: id, kind: "sdp", payload: pc.localDescription.toJSON ? pc.localDescription.toJSON() : pc.localDescription }); })
        .catch(function () {}).then(function () { p.making = false; });
    };
    pc.oniceconnectionstatechange = function () {
      if (pc.iceConnectionState === "failed") { try { pc.restartIce(); } catch (e) {} }
      if (pc.iceConnectionState === "connected" || pc.iceConnectionState === "completed") { var t = tiles[id]; if (t) t.wait.hidden = true; }
    };
    // the lower id starts the call: it creates the m-lines for both audio and video
    if (me.id < id) {
      var aT = pc.addTransceiver("audio", { direction: "sendrecv" }), vT = pc.addTransceiver("video", { direction: "sendrecv" });
      if (audioOnly) { /* video line stays unused */ }
    }
    if (local) attachTracks(p);
    return p;
  }
  function closePeer(id) {
    var p = peers[id]; if (!p) return;
    try { p.pc.close(); } catch (e) {} delete peers[id]; if (id !== me.id) dropTile(id);
  }
  function onSignal(sig) {
    var id = sig.from;
    if (!people[id]) { if (pending.length < 100) pending.push(sig); return; }   // sender not in our roster yet: retry after the next poll
    if (!peers[id] && !shouldConnect(id)) return;
    var p = peers[id] || makePeer(id), pc = p.pc, data;
    try { data = typeof sig.payload === "string" ? JSON.parse(sig.payload) : sig.payload; } catch (e) { return; }
    if (sig.kind === "sdp") {
      var collision = data.type === "offer" && (p.making || pc.signalingState !== "stable");
      p.ignore = !p.polite && collision; if (p.ignore) return;
      var chain = collision ? pc.setLocalDescription({ type: "rollback" }) : Promise.resolve();
      chain.then(function () { return pc.setRemoteDescription(data); }).then(function () {
        p.remoteSet = true; var q = p.queue.splice(0); q.forEach(function (c) { pc.addIceCandidate(c).catch(function () {}); });
        if (data.type === "offer") { if (local) attachTracks(p); return pc.setLocalDescription().then(function () { return api("rtc/signal/", { to: id, kind: "sdp", payload: pc.localDescription.toJSON ? pc.localDescription.toJSON() : pc.localDescription }); }); }
      }).catch(function () {});
    } else if (sig.kind === "ice") {
      if (p.ignore) return;
      if (!p.remoteSet) p.queue.push(data); else pc.addIceCandidate(data).catch(function () {});
    }
  }

  // ---------- room state from the server
  function sync(list, myRole) {
    var next = {}; list.forEach(function (x) { next[x.id] = x; });
    var prev = me.role, roleChanged = myRole !== prev; me.role = myRole;
    Object.keys(people).forEach(function (id) { if (!next[id] && +id !== me.id) { closePeer(+id); } });
    people = next;
    renderPeople();
    var pub = me.role === "host" || me.role === "speaker";
    if (roleChanged) {
      if (pub) { getLocal().then(function () { Object.keys(peers).forEach(function (id) { attachTracks(peers[id]); }); connectAll(); renderControls(); }).catch(function () {}); }
      else if (prev === "speaker") { stopLocal(); renderControls(); }
    }
    Object.keys(peers).forEach(function (id) { if (!shouldConnect(+id)) closePeer(+id); });
    connectAll();
    var again = pending.splice(0); again.forEach(onSignal);
    list.forEach(function (x) { if (x.role === "viewer" && x.id !== me.id && tiles[x.id]) dropTile(x.id); });   // a demoted speaker leaves the stage
    list.forEach(function (x) { var t = tiles[x.id]; if (t) t.label.textContent = x.name + (x.role === "host" ? " · " + T.host : ""); });
  }
  function connectAll() {
    Object.keys(people).forEach(function (id) { id = +id; if (id !== me.id && shouldConnect(id) && !peers[id]) makePeer(id); });
  }
  function renderPeople() {
    peopleEl.textContent = "";
    var arr = Object.keys(people).map(function (k) { return people[k]; });
    arr.sort(function (a, b) { return (a.role === "host" ? -1 : 0) - (b.role === "host" ? -1 : 0) || (b.hand - a.hand) || a.name.localeCompare(b.name); });
    $(".lr-count").textContent = arr.length;
    arr.forEach(function (x) {
      var row = el("div", "lr-p"); row.appendChild(el("span", "lr-pn", x.name + (x.id === me.id ? " (" + T.you + ")" : "")));
      var tag = x.role === "host" ? T.host : (x.role === "speaker" ? T.speaker : ""); if (tag) row.appendChild(el("span", "chip", tag));
      if (x.hand) row.appendChild(el("span", "lr-hand", "✋"));
      if (isHost && x.id !== me.id) {
        var acts = el("span", "lr-acts");
        if (x.role === "viewer") acts.appendChild(btn(T.allow, function () { act(x.id, "speaker"); }));
        if (x.role === "speaker") acts.appendChild(btn(T.mute, function () { act(x.id, "viewer"); }));
        acts.appendChild(btn(T.remove, function () { act(x.id, "kick"); }, true));
        row.appendChild(acts);
      }
      peopleEl.appendChild(row);
    });
  }
  function btn(t, fn, danger) { var b = el("button", "btn btn-ghost btn-sm" + (danger ? " lr-danger" : ""), t); b.type = "button"; b.onclick = fn; return b; }
  function act(user, action) { api("rtc/role/", { user: user, action: action }).then(function (r) { if (!r.ok) say(r.error || T.error); }); }

  function renderControls() {
    ctl.textContent = "";
    var pub = me.role === "host" || me.role === "speaker";
    if (pub) {
      var mic = btn(T.mic, function () { var t = local && local.getAudioTracks()[0]; if (t) { t.enabled = !t.enabled; mic.classList.toggle("off", !t.enabled); mic.textContent = t.enabled ? T.mic : T.micOff; } });
      ctl.appendChild(mic);
      if (!audioOnly) {
        var cam = btn(T.cam, function () { if (!camTrack) return; camTrack.enabled = !camTrack.enabled; cam.classList.toggle("off", !camTrack.enabled); cam.textContent = camTrack.enabled ? T.cam : T.camOff; });
        ctl.appendChild(cam);
        if (navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia) ctl.appendChild(btn(sharing ? T.stopShare : T.share, toggleShare));
      }
    } else {
      var h = btn(T.hand, function () { api("rtc/hand/", {}).then(function (r) { h.classList.toggle("on", !!r.hand); }); });
      ctl.appendChild(h);
    }
    var lv = btn(T.leave, function () { leave(true); }, true); ctl.appendChild(lv);
  }
  function toggleShare() {
    if (sharing) { endShare(); return; }
    navigator.mediaDevices.getDisplayMedia({ video: true }).then(function (s) {
      screenTrack = s.getVideoTracks()[0]; sharing = true; screenTrack.onended = endShare;
      Object.keys(peers).forEach(function (id) { attachTracks(peers[id]); });
      var t = tiles[me.id]; if (t) { t.video.srcObject = new MediaStream([screenTrack]); }
      renderControls();
    }).catch(function () {});
  }
  function endShare() {
    if (screenTrack) screenTrack.stop(); screenTrack = null; sharing = false;
    Object.keys(peers).forEach(function (id) { attachTracks(peers[id]); });
    var t = tiles[me.id]; if (t && local) t.video.srcObject = local;
    renderControls();
  }

  // ---------- chat
  function addChat(m) {
    var row = el("div", "lr-msg"); row.appendChild(el("b", null, m.name + ": ")); row.appendChild(document.createTextNode(m.body));
    chatLog.appendChild(row); chatLog.scrollTop = chatLog.scrollHeight;
  }
  chatForm.addEventListener("submit", function (e) {
    e.preventDefault(); var i = chatForm.querySelector("input"), v = i.value.trim(); if (!v) return; i.value = "";
    api("rtc/chat/", { body: v });
  });

  // ---------- polling loop
  function tick() {
    if (!running) return;
    if (busy) { timer = setTimeout(tick, 600); return; }
    busy = true;
    api("rtc/poll/?since=" + sinceSig + "&chat=" + sinceChat, undefined, "GET").then(function (r) {
      busy = false;
      if (!r.ok) { say(r.error || T.error); leave(true); return; }
      if (r.status !== "live") { say(T.ended); leave(false); setTimeout(function () { location.reload(); }, 1500); return; }
      sync(r.people, r.me.role);
      r.signals.forEach(function (s) { sinceSig = Math.max(sinceSig, s.id); onSignal(s); });
      r.chat.forEach(function (m) { sinceChat = Math.max(sinceChat, m.id); addChat(m); });
      if (!r.host_online && !isHost) say(T.hostAway); else say("");
      var connecting = Object.keys(peers).some(function (id) { var s = peers[id].pc.iceConnectionState; return s !== "connected" && s !== "completed"; });
      timer = setTimeout(tick, connecting || r.signals.length ? 900 : 2500);
    }).catch(function () { busy = false; timer = setTimeout(tick, 3000); });
  }

  function join() {
    var b = $(".lr-go"); b.disabled = true; say("…");
    api("rtc/join/", {}).then(function (r) {
      if (!r.ok) { b.disabled = false; say(r.error || T.error); return; }
      cfg = r; me = r.me; audioOnly = r.audio_only; sinceChat = r.last_chat; sinceSig = 0; pending = [];
      joinBox.hidden = true; roomBox.hidden = false; running = true;
      var pub = me.role === "host" || me.role === "speaker";
      var ready = pub ? getLocal().catch(function () {}) : Promise.resolve();
      ready.then(function () { renderControls(); tick(); });
    });
  }
  function leave(userAction) {
    running = false; clearTimeout(timer);
    api("rtc/leave/", {});
    Object.keys(peers).forEach(closePeer); stopLocal();
    Object.keys(tiles).forEach(dropTile);
    if (userAction) { roomBox.hidden = true; joinBox.hidden = false; $(".lr-go").disabled = false; }
  }
  $(".lr-go").addEventListener("click", join);
  window.addEventListener("pagehide", function () {
    if (!running || !cfg) return;
    try { fetch(base + "rtc/leave/", { method: "POST", keepalive: true, credentials: "same-origin", headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" }, body: "{}" }); } catch (e) {}
  });
})();
