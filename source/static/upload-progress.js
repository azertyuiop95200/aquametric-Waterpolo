// Envoi de vidéos avec avancement visible (R28). Un envoi classique de formulaire ne montre rien
// pendant de longues minutes sur des fichiers de plusieurs Go : on envoie le même formulaire par
// XMLHttpRequest pour afficher le pourcentage, le débit et le temps restant, puis on suit la
// redirection du serveur comme le ferait le navigateur.
(() => {
  const form = document.getElementById('analysisForm');
  const box = document.getElementById('uploadProgress');
  if (!form || !box || !window.FormData || !window.XMLHttpRequest) return;
  const bar = document.getElementById('uploadProgressBar');
  const text = document.getElementById('uploadProgressText');
  const title = document.getElementById('uploadProgressTitle');
  const fmt = b => b >= 1e9 ? (b / 1e9).toFixed(2) + ' Go' : (b / 1e6).toFixed(0) + ' Mo';
  const dur = s => !isFinite(s) ? '…' : s >= 3600 ? Math.floor(s / 3600) + ' h ' + Math.round((s % 3600) / 60) + ' min'
    : s >= 60 ? Math.round(s / 60) + ' min' : Math.max(1, Math.round(s)) + ' s';
  form.addEventListener('submit', event => {
    const btn = event.submitter;
    if (!btn || event.defaultPrevented) return;
    const enctype = btn.getAttribute('formenctype') || form.enctype;
    if (enctype !== 'multipart/form-data') return;
    const files = [...form.querySelectorAll('input[type=file]:not([disabled])')].flatMap(i => [...i.files]);
    if (!files.length) return;
    let data;
    try { data = new FormData(form, btn); } catch (e) { data = new FormData(form); if (btn.name) data.append(btn.name, btn.value); }
    event.preventDefault();
    const total = files.reduce((s, f) => s + f.size, 0);
    const xhr = new XMLHttpRequest();
    const t0 = Date.now();
    box.hidden = false;
    form.querySelectorAll('button[type=submit]').forEach(b => { b.disabled = true; });
    title.textContent = `Envoi de ${files.length} vidéo(s) · ${fmt(total)}`;
    xhr.upload.onprogress = e => {
      if (!e.lengthComputable) return;
      const pct = 100 * e.loaded / e.total, el = (Date.now() - t0) / 1000, rate = e.loaded / Math.max(el, 0.1);
      bar.value = pct;
      text.textContent = `${pct.toFixed(1)} % · ${fmt(e.loaded)} / ${fmt(e.total)} · ${fmt(rate)}/s · reste ${dur((e.total - e.loaded) / rate)}`;
    };
    xhr.upload.onload = () => {
      bar.removeAttribute('value');
      text.textContent = 'Envoi terminé · préparation de l’analyse (lecture des vidéos)…';
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 400) {
        if (xhr.responseURL && xhr.responseURL !== window.location.href) { window.location.href = xhr.responseURL; return; }
        document.open(); document.write(xhr.responseText); document.close(); return;
      }
      let msg = xhr.statusText || ('HTTP ' + xhr.status);
      try { const j = JSON.parse(xhr.responseText); if (j.detail) msg = j.detail; } catch (e) { /* page HTML */ }
      title.textContent = 'Envoi refusé'; text.textContent = msg;
      form.querySelectorAll('button[type=submit]').forEach(b => { b.disabled = false; });
    };
    xhr.onerror = () => {
      title.textContent = 'Envoi interrompu';
      text.textContent = 'La connexion a été coupée. Vérifiez la connexion puis relancez.';
      form.querySelectorAll('button[type=submit]').forEach(b => { b.disabled = false; });
    };
    xhr.open(form.method || 'POST', btn.formAction || form.action);
    xhr.send(data);
  });
})();
