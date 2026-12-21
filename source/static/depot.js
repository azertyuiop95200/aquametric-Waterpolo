/* R116 : dépôt des vidéos (glisser-déposer), liens vidéo (YouTube…) et feuille de match / stats minute par minute.
   Les PDF sont lus dans la page (pdf.js), les fichiers Excel convertis en tableau (SheetJS), puis le logiciel
   comprend la feuille et en montre le résumé avant de l'utiliser. */
(function () {
  const PDFJS = 'https://cdn.jsdelivr.net/npm/pdfjs-dist@4.4.168/build/';
  const XLSX_URL = 'https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js';
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const fmtMo = (n) => n > 1e9 ? (n / 1e9).toFixed(1) + ' Go' : Math.round(n / 1e6) + ' Mo';

  /* ---------------- vidéos déposées ---------------- */
  function uploadOne(file, dossier, row) {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open('POST', '/analyser/depot/video?nom=' + encodeURIComponent(file.name) + '&dossier=' + encodeURIComponent(dossier || ''));
      x.upload.onprogress = (e) => { if (e.lengthComputable) row.querySelector('.s').textContent = Math.round(100 * e.loaded / e.total) + ' % de ' + fmtMo(e.total); };
      x.onload = () => {
        let j = {}; try { j = JSON.parse(x.responseText); } catch (e) { /* */ }
        if (x.status === 200 && j.chemin) resolve(j); else reject(new Error(j.detail || ('erreur ' + x.status)));
      };
      x.onerror = () => reject(new Error('envoi interrompu'));
      x.send(file);
    });
  }
  async function addVideos(files) {
    const list = $('depot-videos'), dossier = ($('nom-match') && $('nom-match').value) || [($('equipe-a') || {}).value, ($('equipe-b') || {}).value].filter(Boolean).join(' - ');
    const vids = [...files].filter((f) => /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name));
    if (!vids.length) { alert('Aucune vidéo reconnue (mp4, mov, m4v, webm, mkv, avi).'); return; }
    for (const f of vids) {
      const row = document.createElement('label'); row.className = 'vid';
      row.innerHTML = '<input type="checkbox" disabled> <span class="n">' + esc(f.name) + '</span><span class="s">en attente</span>';
      list.appendChild(row);
    }
    const rows = [...list.querySelectorAll('label.vid')].slice(-vids.length);
    for (let i = 0; i < vids.length; i++) {
      try {
        const j = await uploadOne(vids[i], dossier, rows[i]);
        const cb = rows[i].querySelector('input'); cb.disabled = false; cb.checked = true; cb.name = 'video_path'; cb.value = j.chemin;
        rows[i].querySelector('.s').textContent = 'déposée · ' + fmtMo(j.octets);
      } catch (e) { rows[i].querySelector('.s').textContent = 'échec : ' + e.message; }
    }
  }

  /* ---------------- liens vidéo ---------------- */
  function linkList() {
    const t = $('liens-videos'); if (!t) return [];
    return t.value.split(/\s+/).filter((u) => /^https?:\/\//i.test(u));
  }
  function renderLinks() {
    const box = $('liens-captures'); if (!box) return;
    const nom = ($('nom-match') && $('nom-match').value) || [($('equipe-a') || {}).value, ($('equipe-b') || {}).value].filter(Boolean).join(' – ');
    const L = linkList();
    box.innerHTML = L.map((u, i) => {
      const part = L.length === 1 ? 'Match' : 'Q' + Math.min(4, i + 1);
      const href = '/analyser/capturer?url=' + encodeURIComponent(u) + '&match=' + encodeURIComponent(nom) + '&partie=' + encodeURIComponent(part);
      return '<div class="lienrow"><span class="small-note">' + esc(part) + ' · ' + esc(u.length > 60 ? u.slice(0, 57) + '…' : u) + '</span> <a target="_blank" href="' + href + '">Capturer cette vidéo →</a></div>';
    }).join('');
  }

  /* ---------------- feuille de match ---------------- */
  function loadScript(src) {
    return new Promise((ok, ko) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = () => ko(new Error('bibliothèque injoignable (internet ?)')); document.head.appendChild(s); });
  }
  async function pdfText(file) {
    const pdfjs = await import(PDFJS + 'pdf.min.mjs');
    pdfjs.GlobalWorkerOptions.workerSrc = PDFJS + 'pdf.worker.min.mjs';
    const doc = await pdfjs.getDocument({ data: await file.arrayBuffer() }).promise;
    const lines = [], links = [];
    for (let p = 1; p <= doc.numPages; p++) {
      const page = await doc.getPage(p);
      const tc = await page.getTextContent();
      const rows = {};
      tc.items.forEach((it) => { if (!it.str) return; const y = Math.round(it.transform[5] / 3); (rows[y] = rows[y] || []).push(it); });
      Object.keys(rows).map(Number).sort((a, b) => b - a).forEach((y) => {
        const its = rows[y].sort((a, b) => a.transform[4] - b.transform[4]);
        let s = '', end = null;
        its.forEach((it) => { const x = it.transform[4]; if (end !== null) s += (x - end > 12 ? '    ' : (x - end > 1.5 ? ' ' : '')); s += it.str; end = x + (it.width || 0); });
        lines.push(s);
      });
      try { (await page.getAnnotations()).forEach((a) => { if (a.url) links.push(a.url); }); } catch (e) { /* */ }
    }
    return { text: lines.join('\n'), links };
  }
  async function readSheetFile(file) {
    const n = file.name.toLowerCase();
    if (n.endsWith('.pdf')) { const r = await pdfText(file); return { contenu: r.text, type: 'text', liens: r.links }; }
    if (/\.(xlsx|xls|ods)$/.test(n)) {
      if (!window.XLSX) await loadScript(XLSX_URL);
      const wb = window.XLSX.read(await file.arrayBuffer(), { type: 'array' });
      let best = '';
      wb.SheetNames.forEach((sn) => { const c = window.XLSX.utils.sheet_to_csv(wb.Sheets[sn], { FS: ';' }); if (c.length > best.length) best = c; });
      return { contenu: best, type: 'csv' };
    }
    const t = await file.text();
    return { contenu: t, type: n.endsWith('.json') ? 'json' : (n.endsWith('.csv') || n.endsWith('.tsv')) ? 'csv' : /\.html?$/.test(n) ? 'html' : '' };
  }
  function showSheet(j, target) {
    const box = $('feuille-resume');
    if (!j.ok) { box.innerHTML = '<div class="err">' + esc(j.erreur) + '</div>'; return; }
    const r = j.resume, types = Object.entries(r.par_type).map(([k, v]) => v + ' ' + k).join(', ') || 'aucune action datée';
    box.innerHTML = '<div class="okbox"><b>Feuille comprise :</b> ' + esc(r.equipes[0]) + ' ' + (r.score && r.score.A != null ? r.score.A + ' – ' + r.score.B : '–') + ' ' + esc(r.equipes[1]) +
      '<br>' + r.actions + ' action(s) datée(s) : ' + esc(types) + (r.periodes.length ? ' · périodes ' + r.periodes.join(', ') : '') +
      (r.score_quarts.length ? '<br>Score par quart-temps : ' + r.score_quarts.map((q) => 'Q' + q.periode + ' ' + q.A + '-' + q.B).join(' · ') : '') +
      '<br>Effectifs : ' + r.joueuses.A + ' et ' + r.joueuses.B + ' joueuses nommées' +
      (r.sans_equipe ? '<br><span style="color:#b3261e">' + r.sans_equipe + ' action(s) sans équipe reconnue : indiquez les noms des deux équipes ci-dessus puis relisez.</span>' : '') +
      (j.avertissements || []).map((w) => '<br><span class="small-note">' + esc(w) + '</span>').join('') + '</div>';
    if ($('feuille_json')) $('feuille_json').value = JSON.stringify(j.feuille);
    const a = $('equipe-a'), b = $('equipe-b');
    if (a && !a.value && j.feuille.effectifs.A.nom) a.value = j.feuille.effectifs.A.nom;
    if (b && !b.value && j.feuille.effectifs.B.nom) b.value = j.feuille.effectifs.B.nom;
    if (target) target(j);
  }
  async function sendSheet(payload, target) {
    $('feuille-resume').innerHTML = '<span class="small-note">Lecture de la feuille…</span>';
    payload.equipe_a = ($('equipe-a') || {}).value || ''; payload.equipe_b = ($('equipe-b') || {}).value || '';
    const r = await fetch('/analyser/depot/feuille', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    const j = r.ok ? await r.json() : { ok: false, erreur: 'erreur ' + r.status };
    showSheet(j, target);
    return j;
  }
  let lastPayload = null;
  async function sheetFile(file, target) {
    try {
      $('feuille-resume').innerHTML = '<span class="small-note">Lecture de ' + esc(file.name) + '…</span>';
      const f = await readSheetFile(file);
      const yt = (f.liens || []).filter((u) => /youtu\.?be/i.test(u));
      if (yt.length && $('liens-videos') && !$('liens-videos').value.includes(yt[0])) { $('liens-videos').value = ($('liens-videos').value + '\n' + yt[0]).trim(); renderLinks(); }
      lastPayload = { contenu: f.contenu, type: f.type };
      await sendSheet(Object.assign({}, lastPayload), target);
    } catch (e) { $('feuille-resume').innerHTML = '<div class="err">Lecture impossible : ' + esc(e.message) + '</div>'; }
  }

  function dropZone(el, onFiles) {
    if (!el) return;
    ['dragenter', 'dragover'].forEach((t) => el.addEventListener(t, (e) => { e.preventDefault(); el.classList.add('over'); }));
    ['dragleave', 'drop'].forEach((t) => el.addEventListener(t, (e) => { e.preventDefault(); el.classList.remove('over'); }));
    el.addEventListener('drop', (e) => { if (e.dataTransfer.files.length) onFiles(e.dataTransfer.files); });
  }

  /* -------- relecture des quart-temps d'un match existant après ajout de la feuille -------- */
  async function applyToMatch(matchId, j) {
    const box = $('feuille-resume');
    const r = await fetch('/analyser/match/' + matchId + '/feuille', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ feuille: j.feuille }) });
    if (!r.ok) { box.insertAdjacentHTML('beforeend', '<div class="err">Enregistrement impossible (' + r.status + ')</div>'); return; }
    const ids = (await r.json()).a_relire || [];
    const st = document.createElement('div'); st.className = 'small-note'; box.appendChild(st);
    for (let i = 0; i < ids.length; i++) {
      st.textContent = 'Feuille enregistrée. Relecture du quart-temps ' + (i + 1) + '/' + ids.length + ' pour l\'intégrer… (quelques minutes chacun)';
      const q = await fetch('/tracking-3d/jobs/' + ids[i] + '/rejouer-ballon?numeros=0&effectif=1&relire=0', { method: 'POST' });
      if (!q.ok) { st.textContent = 'Échec de la relecture du quart-temps ' + (i + 1) + ' (' + q.status + ')'; return; }
    }
    st.innerHTML = '✓ Feuille intégrée : <a href="/analyser/match/' + matchId + '/rapport-complet">ouvrir le rapport complet</a>';
  }

  window.AquaDepot = {
    init(opts) {
      opts = opts || {};
      const target = opts.matchId ? (j) => {
        const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Utiliser cette feuille pour ce match';
        b.onclick = () => { b.disabled = true; applyToMatch(opts.matchId, j); };
        $('feuille-resume').appendChild(b);
      } : null;
      dropZone($('zone-videos'), addVideos);
      if ($('choix-videos')) $('choix-videos').onchange = (e) => addVideos(e.target.files);
      dropZone($('zone-feuille'), (fs) => sheetFile(fs[0], target));
      if ($('choix-feuille')) $('choix-feuille').onchange = (e) => e.target.files[0] && sheetFile(e.target.files[0], target);
      if ($('lire-lien-feuille')) $('lire-lien-feuille').onclick = () => {
        const u = $('lien-feuille').value.trim(), t = ($('texte-feuille') || {}).value || '';
        lastPayload = u ? { lien: u } : { contenu: t, type: '' };
        sendSheet(Object.assign({}, lastPayload), target);
      };
      if ($('liens-videos')) { $('liens-videos').addEventListener('input', renderLinks); renderLinks(); }
      ['nom-match', 'equipe-a', 'equipe-b'].forEach((id) => $(id) && $(id).addEventListener('input', renderLinks));
    },
  };
})();
