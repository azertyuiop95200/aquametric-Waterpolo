/* P2-843 : fichier vidéo au-dessus de la limite signalé DÈS LE CHOIX, pas après l'envoi complet de plusieurs Go. */
(function () {
  'use strict';
  function size(mb) { return mb >= 1024 ? (mb / 1024).toFixed(1).replace('.', ',') + ' Go' : Math.ceil(mb) + ' Mo'; }
  function problem(input) {
    var max = Number(input.dataset.maxMb), files = Array.prototype.slice.call(input.files || []);
    if (!(max > 0)) return '';
    var big = files.filter(function (f) { return f.size > max * 1048576; });
    if (!big.length) return '';
    return 'Fichier trop lourd pour le site (max ' + max + ' Mo par fichier) : ' +
      big.map(function (f) { return f.name + ' (' + size(f.size / 1048576) + ')'; }).join(', ') +
      '. Exporte-le en 720p, ou coupe-le en plusieurs parties : elles seront assemblées dans l’ordre des noms.';
  }
  function show(input) {
    var text = problem(input), host = input.closest('label') || input, box = host.nextElementSibling;
    if (!box || !box.classList.contains('upload-size-error')) box = null;
    if (!text) { if (box) box.remove(); return false; }
    if (!box) {
      box = document.createElement('p');
      box.className = 'error upload-size-error';
      box.setAttribute('role', 'alert');
      host.insertAdjacentElement('afterend', box);
    }
    box.textContent = text;
    return true;
  }
  document.addEventListener('change', function (event) {
    if (event.target.matches && event.target.matches('input[type=file][data-max-mb]')) show(event.target);
  });
  // Capture : avant les scripts des formulaires (« Envoi en cours… »), et aussi pour un bouton « formnovalidate ».
  document.addEventListener('submit', function (event) {
    var inputs = event.target.querySelectorAll('input[type=file][data-max-mb]:not(:disabled)');
    var bad = Array.prototype.filter.call(inputs, show)[0];
    if (!bad) return;
    event.preventDefault(); event.stopImmediatePropagation();
    bad.focus();
  }, true);
})();
