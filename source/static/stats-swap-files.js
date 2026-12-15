// P2-385 : à l'import de fichiers de stats, une case par fichier « A / B inversées » (fichier codé par le staff
// adverse, où « A » désigne son équipe). Déclaration de l'utilisateur, jamais devinée : envoyée en `fichiers_inverses`.
(function () {
  function render(input) {
    var box = document.getElementById(input.getAttribute('data-swap-target'));
    if (!box) return;
    box.textContent = '';
    var files = Array.prototype.slice.call(input.files || []);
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
  function init() {
    document.querySelectorAll('input[type=file][data-swap-target]').forEach(function (input) {
      input.addEventListener('change', function () { render(input); });
      render(input);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
