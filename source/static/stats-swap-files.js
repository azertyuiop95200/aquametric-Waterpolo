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
    intro.textContent = 'Fichier codé par l’autre équipe (sa colonne équipe met « A » pour elle) ? Coche-le : ses A / B seront inversés.';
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
    });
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
