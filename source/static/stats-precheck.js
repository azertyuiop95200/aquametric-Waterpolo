// P2-726 : pré-lecture des fichiers de stats choisis, AVANT l'envoi. Le serveur dit seulement QUEL réglage facultatif
// ferait lire davantage de lignes (sens de la colonne « Temps », équipe d'un fichier sans colonne équipe, domicile /
// extérieur ou bonnet) ; aucune valeur n'est choisie à la place de l'utilisateur. Les réglages concernés sont signalés
// (et leur volet replié ouvert). Sans réponse (hors ligne, erreur) : rien ne change, l'import contrôle tout.
// Branchement (P2-727) : <input type="file" data-precheck data-precheck-venue="id" data-precheck-file-team="id"
//   data-precheck-time="id" [data-precheck-details="id"] [data-precheck-match="id du match"]
//   [data-precheck-name-a="id" data-precheck-name-b="id"]>
(function () {
  function byId(id) { return id ? document.getElementById(id) : null; }

  function fields(input) {
    return { notre_equipe: byId(input.getAttribute('data-precheck-venue')),
             equipe_fichiers: byId(input.getAttribute('data-precheck-file-team')),
             colonne_temps: byId(input.getAttribute('data-precheck-time')) };
  }

  function note(input) {
    var id = (input.id || input.getAttribute('data-swap-target') || 'files') + 'PrecheckNote';
    var el = document.getElementById(id);
    if (!el) {
      el = document.createElement('p');
      el.id = id;
      el.className = 'mode-note precheck-note';
      el.setAttribute('role', 'status');
      var details = byId(input.getAttribute('data-precheck-details'));
      var anchor = details || input.closest('label') || input;
      if (!anchor.parentNode) return null;
      anchor.parentNode.insertBefore(el, details ? details : anchor.nextSibling);
    }
    return el;
  }

  function show(input, data) {
    var el = note(input);
    if (!el) return;
    var sels = fields(input);
    Object.keys(sels).forEach(function (k) { if (sels[k]) sels[k].removeAttribute('aria-invalid'); });
    var needs = (data && data.needs) || [];
    var files = (data && data.files) || [];
    if (needs.length) {
      var details = byId(input.getAttribute('data-precheck-details'));
      if (details) details.open = true;
      needs.forEach(function (k) { if (sels[k] && !sels[k].value) sels[k].setAttribute('aria-invalid', 'true'); });
      var which = files.filter(function (f) { return f.needs && f.needs.length; }).map(function (f) { return '« ' + f.name + ' »'; });
      el.textContent = 'Lecture préalable : ' + which.join(', ') + ' ' + (which.length > 1 ? 'seront lus' : 'sera lu')
        + ' seulement si tu précises : ' + needs.map(function (k) { return (data.labels || {})[k] || k; }).join(' ; ')
        + '. Choisis la bonne valeur dans ' + (needs.length > 1 ? 'les réglages signalés' : 'le réglage signalé')
        + ' (rien n’est deviné).';
      el.hidden = false;
      return;
    }
    var rows = files.reduce(function (n, f) { return n + (f.rows || 0); }, 0);
    if (rows > 0) {
      el.textContent = 'Lecture préalable : ' + rows + ' action' + (rows > 1 ? 's' : '') + ' lisible' + (rows > 1 ? 's' : '')
        + ' sans réglage (contrôle complet à l’import).';
      el.hidden = false;
    } else {
      el.textContent = '';
      el.hidden = true;  // feuille de totaux, tableau d'équipes ou fichier refusé : l'import dira pourquoi
    }
  }

  function check(input, seq) {
    var form = input.form;
    var files = Array.prototype.slice.call(input.files || []);
    var mine = ++seq.n;
    if (!files.length || !window.fetch || !window.FormData) { show(input, null); return; }
    var fd = new FormData();
    files.forEach(function (f) { fd.append('files', f, f.name); });
    if (form) {
      ['team_name', 'team_id', 'opponent', 'duree_periode'].forEach(function (n) {
        var field = form.elements[n];
        if (field && field.value) fd.append(n, field.value);
      });
    }
    var a = byId(input.getAttribute('data-precheck-name-a')), b = byId(input.getAttribute('data-precheck-name-b'));
    if (a && a.value) fd.set('team_name', a.value);
    if (b && b.value) fd.set('opponent', b.value);
    var match = input.getAttribute('data-precheck-match');
    if (match) fd.append('match_id', match);
    fetch('/stats/import/precheck', { method: 'POST', body: fd, credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (mine === seq.n && data) show(input, data); })
      .catch(function () { /* pré-lecture facultative : l'import contrôle tout */ });
  }

  function init() {
    document.querySelectorAll('input[type=file][data-precheck]').forEach(function (input) {
      var seq = { n: 0 };
      input.addEventListener('change', function () { check(input, seq); });
      var sels = fields(input);
      Object.keys(sels).forEach(function (k) {  // réglage choisi : la marque « à préciser » disparaît
        var sel = sels[k];
        if (sel) sel.addEventListener('change', function () { if (sel.value) sel.removeAttribute('aria-invalid'); });
      });
      if (input.files && input.files.length) check(input, seq);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
