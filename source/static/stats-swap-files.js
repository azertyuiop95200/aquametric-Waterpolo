// P2-385 : à l'import de fichiers de stats, une case par fichier « A / B inversées » (fichier codé par le staff
// adverse, où « A » désigne son équipe). Déclaration de l'utilisateur, jamais devinée : envoyée en `fichiers_inverses`.
(function () {
  function teamLabel(name) {
    var tlabel = document.createElement('label');
    tlabel.className = 'team-file';
    tlabel.hidden = true;
    tlabel.setAttribute('data-file', name);
    tlabel.appendChild(document.createTextNode(' Équipe de « ' + name + ' » (sans colonne équipe) : '));
    var tsel = document.createElement('select');
    tsel.name = 'equipes_fichiers';
    [['', 'non précisée'], ['A', 'notre équipe'], ['B', 'adversaire']].forEach(function (o) {
      var opt = document.createElement('option');
      opt.value = o[0] ? name + '=' + o[0] : '';
      opt.textContent = o[1];
      tsel.appendChild(opt);
    });
    tlabel.appendChild(tsel);
    return tlabel;
  }
  // P2-1319 : sigle de club refusé (« LUC » pour un match saisi « Lille – Granville ») : l'utilisatrice dit quelle équipe il
  // désigne ; envoyé en `sigles_fichiers` (« LUC=A »). Montré seulement quand la pré-lecture le demande, jamais choisi pour elle.
  // P2-1320 : `kept` = choix gardé d'un import précédent de ce match (« A » / « B ») : présélectionné ; « non précisé » envoie
  // alors « LUC= », qui l'efface.
  function acronymLabel(code, kept) {
    var label = document.createElement('label');
    label.className = 'acronym-file';
    label.setAttribute('data-code', code);
    if (kept) label.setAttribute('data-kept', kept);
    label.appendChild(document.createTextNode(' Sigle « ' + code + ' » (nom de club non saisi en entier pour le match'
      + (kept ? ' ; choix gardé d’un import précédent' : '') + ') : '));
    var sel = document.createElement('select');
    sel.name = 'sigles_fichiers';
    [['', 'non précisé (lignes refusées)'], ['A', 'notre équipe'], ['B', 'adversaire']].forEach(function (o) {
      var opt = document.createElement('option');
      opt.value = o[0] ? code + '=' + o[0] : (kept ? code + '=' : '');
      opt.textContent = o[1];
      if (kept && o[0] === kept) opt.selected = true;
      sel.appendChild(opt);
    });
    label.appendChild(sel);
    return label;
  }
  function render(input, archives) {
    var box = document.getElementById(input.getAttribute('data-swap-target'));
    if (!box) return;
    box.textContent = '';
    // P2-807 : archive .zip : ses fichiers (noms lus par la pré-lecture) remplacent son nom dans la liste.
    var files = [];
    Array.prototype.slice.call(input.files || []).forEach(function (f) {
      var inner = archives && archives[f.name];
      if (inner) inner.forEach(function (n) { files.push({ name: n }); });
      else if (!/\.zip$/i.test(f.name)) files.push(f);
    });
    if (!files.length) { box.hidden = true; return; }
    var intro = document.createElement('small');
    intro.textContent = 'Fichier codé par l’autre équipe (sa colonne équipe met « A » pour elle) ? Coche-le : ses A / B seront inversés. Tableau de totaux par équipe ou feuille par joueuse d’une seule période ? Choisis sa période (additionnée seulement si P1 à P4 sont toutes importées).';
    box.appendChild(intro);
    files.forEach(function (f) {
      var label = document.createElement('label');
      label.className = 'swap-file';
      var cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.name = 'fichiers_inverses';
      cb.value = f.name;
      label.appendChild(cb);
      label.appendChild(document.createTextNode(' A / B inversées dans « ' + f.name + ' »'));
      box.appendChild(label);
      // P2-513 : tableau de totaux par équipe d'UNE période (scores partiels) : période déclarée, jamais devinée ;
      // les tableaux de période ne sont additionnés que si P1 à P4 sont toutes importées.
      var plabel = document.createElement('label');
      plabel.className = 'period-file';
      plabel.appendChild(document.createTextNode(' Période de « ' + f.name + ' » : '));
      var sel = document.createElement('select');
      sel.name = 'periodes_fichiers';
      [['', 'match complet (ou fichier d’actions)'], ['1', 'P1 seulement'], ['2', 'P2 seulement'],
       ['3', 'P3 seulement'], ['4', 'P4 seulement'], ['5', 'prolongation 1'], ['6', 'prolongation 2']]
        .forEach(function (o) {
          var opt = document.createElement('option');
          opt.value = o[0] ? f.name + '=' + o[0] : '';
          opt.textContent = o[1];
          sel.appendChild(opt);
        });
      plabel.appendChild(sel);
      box.appendChild(plabel);
      // P2-1220 : équipe de CE fichier (sans colonne équipe) : montrée quand la pré-lecture la demande, pour importer
      // ensemble « feuille1.csv » (notre équipe) et « feuille2.csv » (adversaire). Jamais choisie à la place de l'utilisateur.
      box.appendChild(teamLabel(f.name));
    });
    if (files.length >= 2) {
      // P2-519 : feuilles par joueuse d'une période : une joueuse ABSENTE d'une feuille n'a pas joué cette période
      // -> 0 pour les colonnes de cette feuille. Choix déclaré, jamais coché par défaut (sinon : non additionné, dit).
      var zlabel = document.createElement('label');
      zlabel.className = 'period-absent-zero';
      var zcb = document.createElement('input');
      zcb.type = 'checkbox';
      zcb.name = 'periodes_absentes_zero';
      zcb.value = '1';
      zlabel.appendChild(zcb);
      zlabel.appendChild(document.createTextNode(' Feuilles par joueuse par période : une joueuse absente d’une feuille n’a pas joué cette période (comptée 0, signalé dans les points à vérifier)'));
      box.appendChild(zlabel);
    }
    box.hidden = false;
  }
  // P3-726 : pré-lecture des fichiers choisis (POST /stats/import/preview, même lecture que l'import) : si l'import
  // refuserait un fichier faute de sens déclaré pour sa colonne « Temps », le réglage est ouvert et signalé AVANT
  // l'envoi. P3-727 : idem pour l'équipe des fichiers sans colonne équipe (seulement si les deux noms d'équipe sont
  // connus). Aucune valeur n'est choisie à la place de l'utilisateur ; en cas d'échec réseau, rien ne change.
  // P2-730 : idem pour une colonne équipe « Home / Away » ou « Blanc / Bleu » (réglage « Notre équipe »), et pour les
  // feuilles de totaux par joueuse.
  var QUESTIONS = [
    { field: 'notre_equipe', key: 'domicile_a_preciser', text: function (n) {
      return 'la colonne équipe dit domicile / extérieur ou une couleur de bonnet. Choisis ici où jouait ou quel bonnet '
        + 'portait ton équipe, sinon ' + (n > 1 ? 'leurs lignes seront refusées' : 'ses lignes seront refusées')
        + ' à l’import.'; } },
    { field: 'colonne_temps', key: 'temps_a_preciser', text: function (n) {
      return 'la colonne de temps ne dit pas si c’est le temps restant au tableau, le temps écoulé dans la période ou '
        + 'le temps de la vidéo. Choisis-le ici, sinon ' + (n > 1 ? 'ces fichiers seront refusés' : 'ce fichier sera refusé')
        + ' à l’import.'; } },
    { field: 'equipe_fichiers', key: 'equipe_a_preciser', text: function (n) {
      return (n > 1 ? 'ces fichiers n’ont' : 'ce fichier n’a') + ' pas de colonne équipe. Choisis ici l’équipe qu’'
        + (n > 1 ? 'ils concernent (ou celle de chacun dans la liste des fichiers)' : 'il concerne') + ', sinon ' + (n > 1 ? 'ils seront refusés' : 'il sera refusé')
        + ' à l’import.'; } }
  ];
  function noteFor(select) {
    var id = (select.id || select.name) + 'Preview';
    var note = document.getElementById(id);
    if (!note) {
      note = document.createElement('small');
      note.id = id;
      note.className = 'time-column-preview';
      note.setAttribute('role', 'status');
      note.hidden = true;
      var anchor = select.closest('label') || select;
      anchor.parentNode.insertBefore(note, anchor.nextSibling);
      select.addEventListener('change', function () { if (select.value) note.hidden = true; });
    }
    return note;
  }
  function preview(input) {
    var form = input.form;
    if (!form || !window.fetch || !window.FormData) return;
    var asked = QUESTIONS.map(function (q) {
      var select = form.querySelector('select[name=' + q.field + ']');
      return select ? { q: q, select: select, note: noteFor(select) } : null;
    }).filter(Boolean);
    // P2-731 : tableaux de totaux par équipe aux scores différents sans période déclarée : note dans la liste des
    // fichiers (au-dessus des « Période de … »), jamais de période choisie à la place de l'utilisateur.
    var box = document.getElementById(input.getAttribute('data-swap-target'));
    var periodNote = box ? box.querySelector('.period-preview') : null;
    if (periodNote) { periodNote.hidden = true; periodNote.textContent = ''; }
    if (!asked.length && !box) return;
    asked.forEach(function (a) { a.note.hidden = true; a.note.textContent = ''; });
    var files = Array.prototype.slice.call(input.files || []);
    if (!files.length) return;
    var data = new FormData();
    files.forEach(function (f) { data.append('files', f, f.name); });
    var m = (form.getAttribute('action') || '').match(/^\/matches\/(\d+)\//);
    if (m) data.append('match_id', m[1]);
    ['team_name', 'opponent', 'colonne_temps', 'notre_equipe'].forEach(function (n) {
      var field = form.querySelector('[name=' + n + ']');
      if (field && field.value) data.append(n, field.value);
    });
    if (box) {
      box.querySelectorAll('select[name=periodes_fichiers]').forEach(function (sel) {
        if (sel.value) data.append('periodes_fichiers', sel.value);
      });
      box.querySelectorAll('select[name=equipes_fichiers]').forEach(function (sel) {
        if (sel.value) data.append('equipes_fichiers', sel.value);
      });
      box.querySelectorAll('select[name=sigles_fichiers]').forEach(function (sel) {
        if (sel.value) data.append('sigles_fichiers', sel.value);
      });
    }
    var token = (input._previewToken || 0) + 1;
    input._previewToken = token;
    fetch('/stats/import/preview', { method: 'POST', body: data, credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (res) {
        if (!res || token !== input._previewToken) return;
        var archived = Object.keys(res.fichiers_archives || {}).length ? JSON.stringify(res.fichiers_archives) : '';
        if (box && archived && input._archives !== archived) {
          input._archives = archived;
          render(input, res.fichiers_archives);
          periodNote = null;
        }
        // P2-1220 : plusieurs fichiers sans colonne équipe : un choix par fichier (en plus du choix commun).
        var teamNames = res.equipe_a_preciser || [];
        // P2-1221 : classeur Excel à plusieurs onglets sans colonne équipe (« classeur.xlsx › Feuil1 ») : un choix par
        // onglet, ajouté après le choix du classeur (les onglets ne sont connus que par la pré-lecture).
        if (box && teamNames.length > 1) teamNames.forEach(function (n) {
          var known = Array.prototype.some.call(box.querySelectorAll('label.team-file'), function (l) {
            return l.getAttribute('data-file') === n;
          });
          if (known || n.indexOf(' › ') < 0) return;
          var book = n.split(' › ')[0], after = null;
          box.querySelectorAll('label.team-file').forEach(function (l) {
            var f = l.getAttribute('data-file');
            if (f === book || f.indexOf(book + ' › ') === 0) after = l;
          });
          var nl = teamLabel(n);
          if (after) box.insertBefore(nl, after.nextSibling); else box.appendChild(nl);
        });
        if (box) box.querySelectorAll('label.team-file').forEach(function (l) {
          var sel = l.querySelector('select');
          if (teamNames.indexOf(l.getAttribute('data-file')) >= 0 && (teamNames.length > 1 || !l.hidden)) {  // P2-1221 : reste montré quand l'autre est choisi
            l.hidden = false;
            var tdetails = box.closest('details');
            if (tdetails) tdetails.open = true;
          } else if (!sel.value) l.hidden = true;
        });
        // P2-1319 : un choix par sigle refusé ; un sigle déjà choisi reste montré (il n'est plus demandé une fois lu).
        var codes = res.sigle_a_preciser || [];
        if (box) {
          box.querySelectorAll('label.acronym-file').forEach(function (l) {
            if (codes.indexOf(l.getAttribute('data-code')) < 0 && !l.querySelector('select').value) l.remove();
          });
          var kept = res.sigles_gardes || {};
          Object.keys(kept).forEach(function (c) {
            var known = Array.prototype.some.call(box.querySelectorAll('label.acronym-file'), function (l) {
              return l.getAttribute('data-code') === c;
            });
            if (!known) box.insertBefore(acronymLabel(c, kept[c]), box.querySelector('label:not(.acronym-file)'));
          });
          codes.forEach(function (c) {
            var known = Array.prototype.some.call(box.querySelectorAll('label.acronym-file'), function (l) {
              return l.getAttribute('data-code') === c;
            });
            if (!known) box.insertBefore(acronymLabel(c), box.querySelector('label:not(.acronym-file)'));
          });
          if (codes.length || Object.keys(kept).length) {
            box.hidden = false;
            var adetails = box.closest('details');
            if (adetails) adetails.open = true;
          }
        }
        asked.forEach(function (a) {
          var names = res[a.q.key] || [];
          if (!names.length || a.select.value) return;
          a.note.textContent = '« ' + names.join(' », « ') + ' » : ' + a.q.text(names.length);
          a.note.hidden = false;
          var details = a.select.closest('details');
          if (details) details.open = true;
        });
        var periodNames = res.periode_a_preciser || [];
        if (box && periodNames.length) {
          if (!periodNote) {
            periodNote = document.createElement('small');
            periodNote.className = 'time-column-preview period-preview';
            periodNote.setAttribute('role', 'status');
            var first = box.querySelector('label');
            box.insertBefore(periodNote, first);
          }
          // P2-732 : même note pour des feuilles de totaux par joueuse qui se contredisent d'un fichier à l'autre.
          periodNote.textContent = '« ' + periodNames.join(' », « ') + ' » : totaux différents d’un fichier à l’autre '
            + '(score ou valeurs d’une même joueuse). Fichiers d’une seule période ? Choisis la période de chacun ci-dessous '
            + '(additionnés seulement si P1 à P4 sont toutes là) ; sinon importe un seul fichier du match complet — tels '
            + 'quels, l’import les refusera ou ignorera les lignes qui se contredisent.';
          periodNote.hidden = false;
          var pdetails = box.closest('details');
          if (pdetails) pdetails.open = true;
        }
      })
      .catch(function () {});
  }
  function init() {
    document.querySelectorAll('input[type=file][data-swap-target]').forEach(function (input) {
      input.addEventListener('change', function () { input._archives = ''; render(input); preview(input); });
      // P3-727 : noms d'équipe saisis après le choix des fichiers (Nouvelle analyse) : pré-lecture refaite.
      // P3-729 : sens de la colonne « Temps » choisi : pré-lecture refaite (question d'équipe éventuelle ensuite).
      ['team_name', 'opponent', 'colonne_temps', 'notre_equipe'].forEach(function (n) {
        var field = input.form && input.form.querySelector('[name=' + n + ']');
        if (field) field.addEventListener('change', function () { preview(input); });
      });
      // P2-731 : période d'un fichier choisie : pré-lecture refaite (note retirée quand chaque tableau a sa période).
      var box = document.getElementById(input.getAttribute('data-swap-target'));
      if (box) box.addEventListener('change', function (e) {
        if (e.target && (e.target.name === 'periodes_fichiers' || e.target.name === 'equipes_fichiers'
                         || e.target.name === 'sigles_fichiers')) preview(input);
      });
      render(input);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
