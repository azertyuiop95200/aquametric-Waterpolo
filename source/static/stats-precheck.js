// P2-726 : pré-lecture des fichiers de stats choisis dans « Nouvelle analyse », AVANT l'envoi. Le serveur dit seulement
// QUEL réglage facultatif ferait lire davantage de lignes (sens de la colonne « Temps », équipe d'un fichier sans colonne
// équipe, domicile / extérieur ou bonnet) ; aucune valeur n'est choisie à la place de l'utilisateur. Le volet de réglages
// est ouvert et les réglages concernés sont signalés. Sans réponse (hors ligne, erreur) : rien ne change.
(function () {
  var FIELDS = { notre_equipe: 'statsVenue', equipe_fichiers: 'statsFileTeam', colonne_temps: 'statsTimeColumn' };
  var seq = 0;

  function note(form) {
    var el = document.getElementById('statsPrecheckNote');
    if (!el) {
      el = document.createElement('p');
      el.id = 'statsPrecheckNote';
      el.className = 'mode-note';
      el.setAttribute('role', 'status');
      var details = document.getElementById('statsSettings');
      if (details && details.parentNode) details.parentNode.insertBefore(el, details);
      else return null;
    }
    return el;
  }

  function clearMarks() {
    Object.keys(FIELDS).forEach(function (k) {
      var sel = document.getElementById(FIELDS[k]);
      if (sel) sel.removeAttribute('aria-invalid');
    });
  }

  function show(form, data) {
    var el = note(form);
    if (!el) return;
    clearMarks();
    var needs = (data && data.needs) || [];
    var files = (data && data.files) || [];
    if (needs.length) {
      var details = document.getElementById('statsSettings');
      if (details) details.open = true;
      needs.forEach(function (k) {
        var sel = document.getElementById(FIELDS[k]);
        if (sel && !sel.value) sel.setAttribute('aria-invalid', 'true');
      });
      var which = files.filter(function (f) { return f.needs && f.needs.length; }).map(function (f) { return '« ' + f.name + ' »'; });
      el.textContent = 'Lecture préalable : ' + which.join(', ') + ' ' + (which.length > 1 ? 'seront lus' : 'sera lu')
        + ' seulement si tu précises : ' + needs.map(function (k) { return (data.labels || {})[k] || k; }).join(' ; ')
        + '. Choisis la bonne valeur ci-dessous (rien n’est deviné).';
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

  function check(input) {
    var form = input.form;
    var files = Array.prototype.slice.call(input.files || []);
    var mine = ++seq;
    if (!form || !files.length || !window.fetch || !window.FormData) { show(form, null); return; }
    var fd = new FormData();
    files.forEach(function (f) { fd.append('files', f, f.name); });
    ['team_name', 'team_id', 'opponent', 'duree_periode'].forEach(function (n) {
      var field = form.elements[n];
      if (field && field.value) fd.append(n, field.value);
    });
    fetch('/stats/import/precheck', { method: 'POST', body: fd, credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (mine === seq && data) show(form, data); })
      .catch(function () { /* pré-lecture facultative : l'import contrôle tout */ });
  }

  function init() {
    var input = document.getElementById('statsFilesInput');
    if (!input) return;
    input.addEventListener('change', function () { check(input); });
    Object.keys(FIELDS).forEach(function (k) {  // réglage choisi : la marque « à préciser » disparaît
      var sel = document.getElementById(FIELDS[k]);
      if (sel) sel.addEventListener('change', function () { if (sel.value) sel.removeAttribute('aria-invalid'); });
    });
    if (input.files && input.files.length) check(input);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
