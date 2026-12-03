/* AquaMetric · Tracking 3D : calibration par clics, suivi d'avancement, visionneuse 3D (Canvas 2D, sans dépendance). */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var fmt = function (x, d) { if (x === null || x === undefined || isNaN(x)) return "—"; return Number(x).toFixed(d === undefined ? 1 : d).replace(".", ","); };
  var esc = function (v) { return String(v === null || v === undefined ? "" : v).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };

  function postJSON(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, body: j }; }); });
  }
  function errText(res) {
    var d = res.body && (res.body.error || res.body.detail);
    if (Array.isArray(d)) d = d.map(function (x) { return x.msg; }).join(" ; ");
    return d || ("Erreur " + res.status);
  }

  /* ------------------------------------------------------------ progression */
  function poll(jobId, onDone) {
    var bar = $("#t3d-bar"), msg = $("#t3d-pmsg");
    function tick() {
      fetch("/tracking-3d/jobs/" + jobId + "/status", { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (j) {
        if (bar) bar.style.width = (j.progress || 0) + "%";
        if (msg) msg.textContent = (j.message || "") + (j.status === "running" ? " · " + (j.progress || 0) + " %" : "");
        if (j.status === "done") { onDone(); return; }
        if (j.status === "error") { if (msg) { msg.classList.add("t3d-err"); } return; }
        setTimeout(tick, 2500);
      }).catch(function () { setTimeout(tick, 5000); });
    }
    tick();
  }

  /* ------------------------------------------------------------ calibration */
  function initCalibration(root) {
    var jobId = root.dataset.job, W0 = +root.dataset.w, H0 = +root.dataset.h;
    var saved = {}; try { saved = JSON.parse(root.dataset.calib || "{}") || {}; } catch (e) { saved = {}; }
    var img = $("#t3d-frame"), cv = $("#t3d-overlay"), list = $("#t3d-points"), status = $("#t3d-calib-status");
    var L = saved.length || 25, Wd = saved.width || 20, active = 0, grid = null;
    var clicks = {};   // clé "x,y" -> {u,v}
    (saved.points || []).forEach(function (p) { clicks[p.x + "," + p.y] = { u: p.u, v: p.v }; });

    function candidates() {
      var pts = [["Coin proche gauche", 0, 0], ["Coin proche droit", L, 0], ["Coin opposé droit", L, Wd], ["Coin opposé gauche", 0, Wd],
        ["Milieu bord proche", L / 2, 0], ["Milieu bord opposé", L / 2, Wd]];
      [2, 5, 6].forEach(function (d) {
        pts.push(["Ligne " + d + " m gauche · bord proche", d, 0], ["Ligne " + d + " m droite · bord proche", L - d, 0],
          ["Ligne " + d + " m gauche · bord opposé", d, Wd], ["Ligne " + d + " m droite · bord opposé", L - d, Wd]);
      });
      pts.push(["Pied poteau proche · but gauche", 0, Wd / 2 - 1.5], ["Pied poteau éloigné · but gauche", 0, Wd / 2 + 1.5],
        ["Pied poteau proche · but droit", L, Wd / 2 - 1.5], ["Pied poteau éloigné · but droit", L, Wd / 2 + 1.5]);
      return pts;
    }
    function key(p) { return p[1] + "," + p[2]; }
    function renderList() {
      var c = candidates();
      list.innerHTML = c.map(function (p, i) {
        var done = clicks[key(p)];
        return '<li><button type="button" data-i="' + i + '" class="' + (i === active ? "on " : "") + (done ? "done" : "") + '" aria-pressed="' + (i === active) + '">' +
          '<span class="t3d-pnum">' + (i + 1) + "</span>" + esc(p[0]) + ' <small>(' + fmt(p[1], 1) + " ; " + fmt(p[2], 1) + " m)</small>" + (done ? ' <b class="t3d-ok">✓</b>' : "") + "</button></li>";
      }).join("");
      var n = Object.keys(clicks).length;
      status.textContent = n + " repère(s) placé(s)" + (n < 4 ? " · encore " + (4 - n) + " minimum" : n < 6 ? " · 6 ou plus recommandés" : "");
    }
    function size() {
      var r = img.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
      cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
      cv.style.width = r.width + "px"; cv.style.height = r.height + "px";
      draw();
    }
    function draw() {
      var g = cv.getContext("2d"), sx = cv.width / W0, sy = cv.height / H0;
      g.clearRect(0, 0, cv.width, cv.height);
      if (grid) {
        g.lineWidth = 2; g.strokeStyle = "rgba(255,221,0,.9)";
        grid.grid.forEach(function (l) { g.beginPath(); g.moveTo(l[0][0] * sx, l[0][1] * sy); g.lineTo(l[1][0] * sx, l[1][1] * sy); g.stroke(); });
        g.strokeStyle = "rgba(255,70,70,.95)";
        grid.goals.forEach(function (l) { g.beginPath(); l.forEach(function (p, i) { if (i) g.lineTo(p[0] * sx, p[1] * sy); else g.moveTo(p[0] * sx, p[1] * sy); }); g.stroke(); });
      }
      var c = candidates();
      c.forEach(function (p, i) {
        var q = clicks[key(p)]; if (!q) return;
        var x = q.u * sx, y = q.v * sy, r = 7 * (window.devicePixelRatio || 1);
        g.strokeStyle = i === active ? "#ffdd00" : "#ff3b3b"; g.lineWidth = 2.5;
        g.beginPath(); g.moveTo(x - r, y); g.lineTo(x + r, y); g.moveTo(x, y - r); g.lineTo(x, y + r); g.stroke();
        g.font = "600 " + 13 * (window.devicePixelRatio || 1) + "px sans-serif"; g.fillStyle = "#fff";
        g.strokeStyle = "rgba(0,0,0,.7)"; g.lineWidth = 3; g.strokeText(String(i + 1), x + r, y - r); g.fillText(String(i + 1), x + r, y - r);
      });
    }
    list.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-i]"); if (!b) return;
      active = +b.dataset.i; renderList(); draw();
    });
    cv.addEventListener("click", function (e) {
      var r = cv.getBoundingClientRect();
      var u = (e.clientX - r.left) / r.width * W0, v = (e.clientY - r.top) / r.height * H0;
      var c = candidates(); clicks[key(c[active])] = { u: Math.round(u * 10) / 10, v: Math.round(v * 10) / 10 };
      grid = null;
      for (var k = 1; k <= c.length; k++) { var j = (active + k) % c.length; if (!clicks[key(c[j])]) { active = j; break; } }
      renderList(); draw();
    });
    $("#t3d-undo").addEventListener("click", function () { delete clicks[key(candidates()[active])]; grid = null; renderList(); draw(); });
    var poolSel = $("#t3d-pool");
    if (saved.length) { var v = saved.length + "x" + saved.width; poolSel.value = (v === "25x20" || v === "30x20") ? v : "custom"; }
    function poolChange() {
      var custom = poolSel.value === "custom";
      document.querySelectorAll(".t3d-custom").forEach(function (el) { el.hidden = !custom; });
      var oldL = L, oldW = Wd;
      if (custom) { L = +$("#t3d-L").value || L; Wd = +$("#t3d-W").value || Wd; }
      else { var p = poolSel.value.split("x"); L = +p[0]; Wd = +p[1]; }
      if (L !== oldL || Wd !== oldW) { clicks = {}; grid = null; }
      renderList(); draw();
    }
    poolSel.addEventListener("change", poolChange);
    $("#t3d-L").addEventListener("change", poolChange); $("#t3d-W").addEventListener("change", poolChange);
    if (saved.length) { $("#t3d-L").value = L; $("#t3d-W").value = Wd; poolChange(); }

    $("#t3d-check").addEventListener("click", function () {
      var pts = [];
      candidates().forEach(function (p) { var q = clicks[key(p)]; if (q) pts.push({ u: q.u, v: q.v, x: p[1], y: p[2] }); });
      if (pts.length < 4) { status.textContent = "Il faut au moins 4 repères."; return; }
      status.textContent = "Calcul…";
      postJSON("/tracking-3d/jobs/" + jobId + "/calibration", { points: pts, length: L, width: Wd }).then(function (res) {
        if (!res.ok || !res.body.ok) { status.textContent = errText(res); status.classList.add("t3d-err"); return; }
        status.classList.remove("t3d-err");
        grid = res.body; draw();
        var e = res.body.reproj_error_px;
        status.innerHTML = "Erreur de reprojection : <b>" + fmt(e, 1) + " px</b> · caméra à " + fmt(res.body.camera_height_m, 1) + " m de haut. " +
          (e > 6 ? "Erreur élevée : vérifie les repères (la grille jaune doit coller aux lignes)." : "La grille jaune doit coller aux lignes du bassin ; sinon corrige un repère.");
        $("#t3d-start").hidden = false;
      });
    });
    if (saved.points && saved.points.length) { $("#t3d-start").hidden = false; }

    $("#t3d-start").addEventListener("submit", function (e) {
      e.preventDefault();
      var body = {
        start_s: +$("#t3d-s").value || 0, end_s: +$("#t3d-e").value || null,
        team_a_name: $("#t3d-an").value, team_a_color: $("#t3d-ac").value,
        team_b_name: $("#t3d-bn").value, team_b_color: $("#t3d-bc").value,
        team_a_defends_left: $("#t3d-side").value === "left", ocr: $("#t3d-ocr").checked, overlay: $("#t3d-ov").checked,
        save_player_stats: !!($("#t3d-save") && $("#t3d-save").checked), match_date: ($("#t3d-date") && $("#t3d-date").value) || null
      };
      var btn = e.target.querySelector("button[type=submit]"); btn.disabled = true;
      postJSON("/tracking-3d/jobs/" + jobId + "/start", body).then(function (res) {
        if (!res.ok) { btn.disabled = false; status.textContent = errText(res); status.classList.add("t3d-err"); return; }
        $("#t3d-progress").hidden = false;
        poll(jobId, function () { location.href = "/tracking-3d/jobs/" + jobId; });
      });
    });

    if (img.complete) size(); else img.addEventListener("load", size);
    new ResizeObserver(size).observe(img);
    renderList();
  }

  /* ------------------------------------------------------------ visionneuse 3D */
  function initViewer(root) {
    var url = root.dataset.scene; if (!url) return;
    var cv = $("#t3d-canvas"), g = cv.getContext("2d");
    var S = null, idx = 0, playing = false, acc = 0, last = 0;
    var cam = { yaw: 0, pitch: 0.62, dist: 34 };
    var COL = { A: "#f4f6f7", B: "#2a7de1", GK: "#e0454a" };
    var L = 25, W = 20, dpr = 1;

    function basis() {
      var cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
      var C = [cp * Math.sin(cam.yaw) * cam.dist, -cp * Math.cos(cam.yaw) * cam.dist, sp * cam.dist];
      var f = [-C[0] / cam.dist, -C[1] / cam.dist, -C[2] / cam.dist];
      var r = [f[1], -f[0], 0]; var rn = Math.hypot(r[0], r[1]) || 1; r = [r[0] / rn, r[1] / rn, 0];
      var u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]];
      return { C: C, f: f, r: r, u: u, foc: cv.height / (2 * Math.tan(20 * Math.PI / 180)) };
    }
    function proj(B, x, y, z) {
      var d = [x - L / 2 - B.C[0], y - W / 2 - B.C[1], z - B.C[2]];
      var zc = d[0] * B.f[0] + d[1] * B.f[1] + d[2] * B.f[2];
      if (zc < 0.5) return null;
      var xc = d[0] * B.r[0] + d[1] * B.r[1] + d[2] * B.r[2], yc = d[0] * B.u[0] + d[1] * B.u[1] + d[2] * B.u[2];
      return { x: cv.width / 2 + B.foc * xc / zc, y: cv.height / 2 - B.foc * yc / zc, z: zc, k: B.foc / zc };
    }
    function poly(B, pts, fill, stroke, lw) {
      var P = pts.map(function (p) { return proj(B, p[0], p[1], p[2] || 0); });
      if (P.some(function (p) { return !p; })) return;
      g.beginPath(); P.forEach(function (p, i) { if (i) g.lineTo(p.x, p.y); else g.moveTo(p.x, p.y); });
      if (fill) { g.closePath(); g.fillStyle = fill; g.fill(); }
      if (stroke) { g.strokeStyle = stroke; g.lineWidth = (lw || 1) * dpr; g.stroke(); }
    }
    function seg(B, a, b, color, lw) { poly(B, [a, b], null, color, lw); }

    function draw() {
      if (!S) return;
      var B = basis();
      g.clearRect(0, 0, cv.width, cv.height);
      g.fillStyle = "#0b3a4a"; g.fillRect(0, 0, cv.width, cv.height);
      poly(B, [[-6, -6], [L + 6, -6], [L + 6, W + 6], [-6, W + 6]], "#21414c");
      poly(B, [[-2, -1], [L + 2, -1], [L + 2, W + 1], [-2, W + 1]], "#13627a");
      var x, y;
      for (x = 0; x <= L; x += 1) seg(B, [x, 0, 0.01], [x, W, 0.01], "rgba(120,190,210,.16)", 1);
      for (y = 0; y <= W; y += 1) seg(B, [0, y, 0.01], [L, y, 0.01], "rgba(120,190,210,.16)", 1);
      [[2, "#e0454a"], [5, "#ffd23f"], [6, "#3fbf6f"]].forEach(function (m) {
        [m[0], L - m[0]].forEach(function (xx) { seg(B, [xx, 0, .02], [xx, W, .02], m[1], 2); });
      });
      seg(B, [L / 2, 0, .02], [L / 2, W, .02], "#fff", 2);
      poly(B, [[0, 0, .02], [L, 0, .02], [L, W, .02], [0, W, .02], [0, 0, .02]], null, "rgba(255,255,255,.85)", 2);
      var gw = (S.pool.goal_width || 3) / 2, gh = S.pool.goal_height || 0.9;
      [0, L].forEach(function (gx) {
        var back = gx ? gx + 0.5 : gx - 0.5;
        poly(B, [[gx, W / 2 - gw, 0], [back, W / 2 - gw, 0], [back, W / 2 - gw, gh], [back, W / 2 + gw, gh], [back, W / 2 + gw, 0], [gx, W / 2 + gw, 0]], null, "rgba(255,255,255,.35)", 1);
        poly(B, [[gx, W / 2 - gw, 0], [gx, W / 2 - gw, gh], [gx, W / 2 + gw, gh], [gx, W / 2 + gw, 0]], null, "#fff", 3);
      });
      var f = S.frames[idx], items = [];
      (f.p || []).forEach(function (p) {
        var m = S.players[p[0]] || {}; var q = proj(B, p[1], p[2], 0.2); if (q) items.push({ q: q, m: m, kind: "p", x: p[1], y: p[2] });
      });
      if (f.b) { var qb = proj(B, f.b[0], f.b[1], f.b[2]); if (qb) items.push({ q: qb, kind: "b" }); }
      if (f.b) {   // ombre + tige + traînée
        var sh = proj(B, f.b[0], f.b[1], 0.01);
        if (sh) { g.fillStyle = "rgba(0,0,0,.45)"; g.beginPath(); g.ellipse(sh.x, sh.y, 0.25 * sh.k, 0.1 * sh.k, 0, 0, 7); g.fill(); }
        seg(B, [f.b[0], f.b[1], 0.01], [f.b[0], f.b[1], f.b[2]], "rgba(255,210,63,.7)", 1.5);
        var tr = [];
        for (var k = Math.max(0, idx - 14); k <= idx; k++) { var b = S.frames[k].b; if (b) tr.push(b); }
        if (tr.length > 1) poly(B, tr, null, "rgba(255,210,63,.85)", 2);
      }
      items.sort(function (a, b) { return b.q.z - a.q.z; });
      items.forEach(function (it) {
        var q = it.q;
        if (it.kind === "b") {
          var rb = Math.max(3 * dpr, 0.2 * q.k);
          g.fillStyle = "#ffd23f"; g.strokeStyle = "#5a4300"; g.lineWidth = 1.5 * dpr;
          g.beginPath(); g.arc(q.x, q.y, rb, 0, 7); g.fill(); g.stroke();
          return;
        }
        var rp = Math.max(4 * dpr, 0.3 * q.k), col = COL[it.m.cls] || "#ccc";
        var ring = proj(B, it.x, it.y, 0.01);
        if (ring) { g.strokeStyle = col; g.globalAlpha = .35; g.lineWidth = 2 * dpr; g.beginPath(); g.ellipse(ring.x, ring.y, 0.55 * ring.k, 0.22 * ring.k, 0, 0, 7); g.stroke(); g.globalAlpha = 1; }
        var grd = g.createRadialGradient(q.x - rp * .35, q.y - rp * .35, rp * .1, q.x, q.y, rp);
        grd.addColorStop(0, "#fff"); grd.addColorStop(1, col);
        g.fillStyle = grd; g.beginPath(); g.arc(q.x, q.y, rp, 0, 7); g.fill();
        g.strokeStyle = "rgba(0,0,0,.35)"; g.lineWidth = 1 * dpr; g.stroke();
        var lab = String(it.m.label || "");
        g.font = "700 " + 12 * dpr + "px Barlow, system-ui, sans-serif";
        var tw = g.measureText(lab).width, lx = q.x - tw / 2, ly = q.y - rp - 8 * dpr;
        g.fillStyle = "rgba(5,25,33,.82)"; g.fillRect(lx - 4 * dpr, ly - 12 * dpr, tw + 8 * dpr, 16 * dpr);
        g.fillStyle = it.m.cls === "B" ? "#8fc1ff" : it.m.cls === "GK" ? "#ff9a9d" : "#fff"; g.fillText(lab, lx, ly);
      });
    }
    function show(i) {
      if (!S) return;
      idx = Math.max(0, Math.min(S.frames.length - 1, i));
      var f = S.frames[idx];
      $("#t3d-hud-t").textContent = "t = " + fmt(f.t) + " s";
      $("#t3d-hud-b").textContent = f.b ? "ballon " + f.s + " · hauteur " + fmt(f.b[2], 2) + " m" : "ballon non vu";
      $("#t3d-seek").value = idx;
      $("#t3d-time").textContent = fmt(f.t) + " / " + fmt(S.frames[S.frames.length - 1].t) + " s";
      document.querySelectorAll("#t3d-events li").forEach(function (li) { if (li.dataset.t === "") return; var t = +li.dataset.t; li.classList.toggle("on", f.t >= t && f.t <= t + 1.5); });
      draw();
    }
    function resize() {
      dpr = Math.min(2, window.devicePixelRatio || 1);
      var r = root.getBoundingClientRect();
      cv.width = Math.round(r.width * dpr); cv.height = Math.round(r.height * dpr);
      draw();
    }
    function view(v) {
      document.querySelectorAll(".t3d-views button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === v)); });
      if (v === "dessus") { cam.yaw = 0; cam.pitch = 1.53; cam.dist = 40; }
      else if (v === "but") { cam.yaw = -Math.PI / 2; cam.pitch = 0.45; cam.dist = 26; }
      else { cam.yaw = 0; cam.pitch = 0.62; cam.dist = 34; }
      draw();
    }
    /* interactions : glisser = tourner, molette / pincement = zoom */
    var ptrs = {}, pinch = 0;
    cv.addEventListener("pointerdown", function (e) { ptrs[e.pointerId] = [e.clientX, e.clientY]; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener("pointermove", function (e) {
      if (!ptrs[e.pointerId]) return;
      var ids = Object.keys(ptrs);
      if (ids.length === 2) {
        var a = ptrs[ids[0]], b = ptrs[ids[1]]; ptrs[e.pointerId] = [e.clientX, e.clientY];
        var d = Math.hypot(ptrs[ids[0]][0] - ptrs[ids[1]][0], ptrs[ids[0]][1] - ptrs[ids[1]][1]);
        if (pinch) cam.dist = Math.max(8, Math.min(80, cam.dist * pinch / d));
        pinch = d; draw(); return;
      }
      var p = ptrs[e.pointerId];
      cam.yaw -= (e.clientX - p[0]) * 0.008;
      cam.pitch = Math.max(0.08, Math.min(1.55, cam.pitch + (e.clientY - p[1]) * 0.006));
      ptrs[e.pointerId] = [e.clientX, e.clientY]; draw();
    });
    function up(e) { delete ptrs[e.pointerId]; pinch = 0; }
    cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
    cv.addEventListener("wheel", function (e) { e.preventDefault(); cam.dist = Math.max(8, Math.min(80, cam.dist * (e.deltaY > 0 ? 1.1 : 0.9))); draw(); }, { passive: false });
    document.querySelectorAll(".t3d-views button").forEach(function (b) { b.addEventListener("click", function () { view(b.dataset.v); }); });
    $("#t3d-play").addEventListener("click", function () {
      if (!S) return; if (idx >= S.frames.length - 1) show(0);
      playing = !playing; this.textContent = playing ? "Pause" : "Lecture";
    });
    $("#t3d-seek").addEventListener("input", function (e) { show(+e.target.value); });
    document.querySelectorAll("#t3d-events li").forEach(function (li) {
      function go() { if (li.dataset.t === "") return; var t = +li.dataset.t; for (var i = 0; i < S.frames.length; i++) if (S.frames[i].t >= t - 0.3) { show(i); break; } }
      li.addEventListener("click", go); li.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
    });
    function loop(ts) {
      var dt = Math.min(0.1, (ts - last) / 1000); last = ts;
      if (playing && S) {
        acc += dt * S.fps * (+$("#t3d-speed").value || 1);
        var moved = false;
        while (acc >= 1) { acc -= 1; if (idx >= S.frames.length - 1) { playing = false; $("#t3d-play").textContent = "Lecture"; break; } idx++; moved = true; }
        if (moved) show(idx);
      }
      requestAnimationFrame(loop);
    }
    new ResizeObserver(resize).observe(root);
    fetch(url, { credentials: "same-origin" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (d) {
      S = d; L = d.pool.length; W = d.pool.width;
      $("#t3d-seek").max = S.frames.length - 1;
      resize(); show(0); requestAnimationFrame(loop);
    }).catch(function () { $("#t3d-hud-b").textContent = "Scène 3D indisponible"; });
    window.__t3d = { show: show, view: view, state: function () { return { idx: idx, n: S ? S.frames.length : 0 }; } };
  }

  /* ------------------------------------------------------------ nouvelle analyse : 3 chemins */
  function initNew(form) {
    var msg = $("#t3d-new-msg");
    function sync() {
      var m = (form.querySelector("input[name=mode]:checked") || {}).value || "tracking";
      form.querySelectorAll("[data-for]").forEach(function (el) {
        var on = el.dataset.for.split(" ").indexOf(m) >= 0;
        el.hidden = !on;
        el.querySelectorAll("input").forEach(function (i) { i.disabled = !on; });
      });
      form.querySelector("input[name=youtube_url]").required = m !== "tracking";
      form.querySelector("input[name=yt_end]").required = m !== "tracking";
      form.querySelector("input[name=video]").required = m !== "youtube";
    }
    form.querySelectorAll("input[name=mode]").forEach(function (r) { r.addEventListener("change", sync); });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var btn = form.querySelector("button[type=submit]"); btn.disabled = true;
      msg.classList.remove("t3d-err"); msg.textContent = "Envoi en cours…";
      var xhr = new XMLHttpRequest();
      xhr.open("POST", form.action);
      xhr.upload.onprogress = function (ev) { if (ev.lengthComputable) msg.textContent = "Envoi de la vidéo : " + Math.round(100 * ev.loaded / ev.total) + " %"; };
      xhr.onload = function () {
        if (xhr.status >= 200 && xhr.status < 400 && xhr.responseURL && xhr.responseURL.indexOf("/tracking-3d/jobs/") >= 0) { location.href = xhr.responseURL; return; }
        var d = ""; try { d = JSON.parse(xhr.responseText).detail; } catch (err) { d = ""; }
        if (Array.isArray(d)) d = d.map(function (x) { return x.msg; }).join(" ; ");
        msg.textContent = d || ("Erreur " + xhr.status); msg.classList.add("t3d-err"); btn.disabled = false;
      };
      xhr.onerror = function () { msg.textContent = "Connexion interrompue."; msg.classList.add("t3d-err"); btn.disabled = false; };
      xhr.send(new FormData(form));
    });
    sync();
  }

  /* ------------------------------------------------------------ suivi des deux sources */
  function pollSources(w) {
    var job = w.dataset.job, tStart = w.dataset.status, gStart = w.dataset.gemini;
    var tActive = ["queued", "running"].indexOf(tStart) >= 0, gActive = ["queued", "running"].indexOf(gStart) >= 0;
    if (!tActive && !gActive) return;
    var lastDone = -1;
    function tick() {
      fetch("/tracking-3d/jobs/" + job + "/status", { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (j) {
        var bar = $("#t3d-bar"), m = $("#t3d-pmsg");
        if (bar) bar.style.width = (j.progress || 0) + "%";
        if (m) m.textContent = j.message || "";
        var g = j.gemini;
        if (g) {
          var gb = $("#t3d-gbar"), gm = $("#t3d-gmsg");
          if (gb) gb.style.width = (g.progress || 0) + "%";
          if (gm) gm.textContent = g.completed + "/" + g.total + " séquences · " + (g.message || "");
        }
        var tNow = ["queued", "running"].indexOf(j.status) >= 0, gNow = g && g.active;
        var gDone = g ? g.completed : 0;
        // recharger quand une source se termine, ou toutes les 5 séquences Gemini nouvelles
        if ((tActive && !tNow) || (gActive && !gNow) || (lastDone >= 0 && gDone >= lastDone + 5)) { location.reload(); return; }
        if (lastDone < 0) lastDone = gDone;
        setTimeout(tick, 3000);
      }).catch(function () { setTimeout(tick, 6000); });
    }
    tick();
  }

  function initFilter() {
    var bar = document.querySelector(".t3d-filter"); if (!bar) return;
    bar.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-src]"); if (!b) return;
      bar.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      document.querySelectorAll("#t3d-events li[data-src]").forEach(function (li) { li.hidden = !!b.dataset.src && li.dataset.src !== b.dataset.src; });
    });
  }

  function boot() {
    var c = $("#t3d-calib"); if (c) initCalibration(c);
    var v = $("#t3d-viewer"); if (v) initViewer(v);
    var n = $("#t3d-new"); if (n) initNew(n);
    var w = $("#t3d-wait"); if (w) pollSources(w);
    initFilter();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
