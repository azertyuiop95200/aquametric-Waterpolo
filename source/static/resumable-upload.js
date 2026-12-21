/* P1-846 : vidéos envoyées par morceaux, avec progression ; une coupure du réseau reprend où l'envoi s'est arrêté.
   Sans JavaScript, ou pour de petits fichiers, le formulaire part comme avant. */
(function () {
  'use strict';
  var MIN_BYTES = 20 * 1048576, MAX_FAILURES = 20, STALL_MS = 90000;
  var TARGET = /^\/matches(\/\d+\/video\/(attach|replace|append))?$/;
  var STATS = /\.(csv|tsv|txt|xlsx|xlsm|xls|ods|xml|json|zip)$/i;

  function size(bytes) {
    return bytes >= 1073741824 ? (bytes / 1073741824).toFixed(1).replace('.', ',') + ' Go' : Math.round(bytes / 1048576) + ' Mo';
  }
  function left(seconds) {
    if (!isFinite(seconds) || seconds <= 0) return '';
    if (seconds < 60) return ' · moins d’une minute restante';
    var m = Math.round(seconds / 60);
    return ' · environ ' + (m < 60 ? m + ' min' : Math.floor(m / 60) + ' h ' + String(m % 60).padStart(2, '0')) + ' restantes';
  }
  function Stop(message) { this.message = message; }  // erreur définitive : dite à l'utilisateur, pas réessayée

  function answer(xhr) {
    var data = null;
    try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
    if (xhr.status === 200 && data && typeof data.received === 'number') return data;
    if (xhr.status === 409 && data && typeof data.received === 'number') return data;
    if (xhr.status === 401 || (xhr.status === 200 && !data)) {
      throw new Stop('Ta session a expiré. Reconnecte-toi dans un autre onglet, puis clique sur « Reprendre l’envoi ».');
    }
    if (xhr.status === 404) { var lost = new Error('envoi expiré'); lost.restart = true; throw lost; }
    if (xhr.status === 507 || (xhr.status >= 400 && xhr.status < 500 && xhr.status !== 408 && xhr.status !== 429)) {
      throw new Stop((data && typeof data.detail === 'string' && data.detail) || 'Envoi refusé (erreur ' + xhr.status + ').');
    }
    throw new Error('HTTP ' + xhr.status);
  }
  function request(method, url, body, type, onprogress) {
    return new Promise(function (resolve, reject) {
      var xhr = new XMLHttpRequest(), timer;
      function alive() { clearTimeout(timer); timer = setTimeout(function () { xhr.abort(); }, STALL_MS); }
      xhr.open(method, url);
      xhr.setRequestHeader('Content-Type', type);
      xhr.setRequestHeader('Accept', 'application/json');
      if (onprogress) xhr.upload.onprogress = function (e) { alive(); onprogress(e.loaded); };
      xhr.onload = function () { clearTimeout(timer); try { resolve(answer(xhr)); } catch (e) { reject(e); } };
      xhr.onerror = xhr.onabort = function () { clearTimeout(timer); reject(new Error('réseau')); };
      alive();
      xhr.send(body);
    });
  }
  function pause(ms) {  // écourtée dès que le réseau revient
    return new Promise(function (resolve) {
      var timer = setTimeout(done, ms);
      function done() { clearTimeout(timer); window.removeEventListener('online', done); resolve(); }
      window.addEventListener('online', done);
    });
  }
  function begin(file) {
    return request('POST', '/api/envois', JSON.stringify({ name: file.name, size: file.size, modified: file.lastModified || 0 }), 'application/json');
  }

  async function sendFile(file, progress, waiting) {
    var state = null, failures = 0;
    for (;;) {
      try {
        if (!state) state = await begin(file);
        progress(state.received);
        if (state.received >= file.size) return state.id;
        var from = state.received, bytes;
        try { bytes = await file.slice(from, from + state.chunk).arrayBuffer(); } catch (e) {
          throw new Stop('« ' + file.name + ' » n’est plus lisible sur cet appareil : choisis-le de nouveau, l’envoi reprendra où il s’est arrêté.');
        }
        var next = await request('PUT', '/api/envois/' + state.id + '?offset=' + from, bytes, 'application/octet-stream',
          function (loaded) { progress(from + Math.min(loaded, bytes.byteLength)); });
        if (next.received <= from) throw new Error('pas d’avancée');
        state.received = next.received;
        failures = 0;
      } catch (error) {
        if (error instanceof Stop) throw error;
        state = null;  // la position exacte est redemandée au serveur
        failures += 1;
        if (failures >= MAX_FAILURES) throw new Stop('La connexion au serveur ne revient pas. Ce qui est déjà envoyé est gardé 24 h.');
        waiting();
        await pause(Math.min(30000, 1000 * Math.pow(2, failures - 1)));
      }
    }
  }

  function panel(form, button) {
    var box = form.querySelector('.upload-progress');
    if (!box) {
      box = document.createElement('div');
      box.className = 'upload-progress';
      box.style.cssText = 'flex-basis:100%;margin-top:12px';
      box.innerHTML = '<progress max="100" value="0" style="width:100%" aria-label="Envoi de la vidéo"></progress><p role="status" aria-live="polite"></p><button type="button" class="btn secondary" style="display:none">Reprendre l’envoi</button>';
      (button.closest('.actions') || button).insertAdjacentElement(button.closest('.actions') === form ? 'beforeend' : 'afterend', box);
    }
    return { box: box, bar: box.querySelector('progress'), text: box.querySelector('p'), retry: box.querySelector('button') };
  }
  function reset(form) {
    form.querySelectorAll('.envoi-field').forEach(function (el) { el.remove(); });
    form.querySelectorAll('input[data-envoi-off]').forEach(function (el) { el.disabled = false; delete el.dataset.envoiOff; });
    delete form.dataset.envoi;
  }
  function busy(button, on) {
    if (on) {
      if (!button.dataset.idleLabel) button.dataset.idleLabel = button.textContent;
      button.setAttribute('aria-busy', 'true'); button.disabled = true;
      return;
    }
    button.disabled = false; button.removeAttribute('aria-busy');
    if (button.dataset.idleLabel) button.textContent = button.dataset.idleLabel;
  }
  function leaving(event) { event.preventDefault(); event.returnValue = ''; }

  // Envoie les fichiers l'un après l'autre ; show(pourcentage, texte) à chaque étape ; renvoie leurs clés.
  async function sendAll(videos, show) {
    var total = videos.reduce(function (n, f) { return n + f.size; }, 0);
    var before = 0, started = null, percent = 0, lock = null, ids = [];
    window.addEventListener('beforeunload', leaving);
    try { if (navigator.wakeLock) lock = await navigator.wakeLock.request('screen'); } catch (e) { lock = null; }
    try {
      for (var i = 0; i < videos.length; i++) {
        var label = videos.length > 1 ? 'Fichier ' + (i + 1) + ' sur ' + videos.length + ' · ' : '';
        ids.push(await sendFile(videos[i], function (sent) {
          var done = before + sent, now = Date.now();
          if (!started || done < started.done) started = { done: done, at: now };
          var speed = (done - started.done) / Math.max(1, (now - started.at) / 1000);
          percent = 100 * done / total;
          show(percent, label + Math.floor(percent) + ' % (' + size(done) + ' sur ' + size(total) + ')' +
            (now - started.at > 5000 && speed > 0 ? left((total - done) / speed) : '') + '. Garde cette page ouverte.');
        }, function () {
          started = null;
          show(percent, 'Connexion interrompue à ' + Math.floor(percent) + ' % : reprise automatique dès qu’elle revient. Rien n’est perdu.');
        }));
        before += videos[i].size;
      }
    } catch (error) {
      throw error instanceof Stop ? error : new Stop('Envoi interrompu.');
    } finally {
      window.removeEventListener('beforeunload', leaving);
      if (lock) lock.release().catch(function () {});
    }
    return ids;
  }
  function useful(videos) {  // sous 20 Mo, une seule requête suffit
    return Boolean(Blob.prototype.arrayBuffer) && videos.every(function (f) { return f.size; }) &&
      videos.reduce(function (n, f) { return n + f.size; }, 0) >= MIN_BYTES;
  }
  window.AquaEnvoi = { sendAll: sendAll, useful: useful };  // formulaire Tracking 3D (tracking3d.js)

  async function run(form, button, input, videos, others) {
    var ui = panel(form, button), ids;
    form.dataset.envoi = '1';
    ui.retry.style.display = 'none'; ui.box.hidden = false;
    // Le formulaire doit garder le fichier choisi au moment du clic : plus de changement pendant l'envoi.
    input.disabled = true; input.dataset.envoiOff = '1';
    setTimeout(function () { if (form.dataset.envoi === '1') { busy(button, true); button.textContent = 'Envoi en cours…'; } }, 0);
    try {
      ids = await sendAll(videos, function (percent, text) { ui.bar.value = percent; ui.text.textContent = text; });
    } catch (error) {
      reset(form); delete form.dataset.sending; busy(button, false);
      ui.text.textContent = error.message;
      ui.retry.style.display = '';
      ui.retry.onclick = function () { form.requestSubmit(button); };
      return;
    }
    ui.bar.value = 100;
    ui.text.textContent = 'Vidéo reçue. Ouverture du match…';
    ids.forEach(function (id) {
      var field = document.createElement('input');
      field.type = 'hidden'; field.name = 'video_envois'; field.value = id; field.className = 'envoi-field';
      form.appendChild(field);
    });
    if (others.length) {  // fichier de statistiques choisi avec les vidéos : envoyé normalement
      var rest = document.createElement('input'), bag = new DataTransfer();
      others.forEach(function (f) { bag.items.add(f); });
      rest.type = 'file'; rest.name = input.name; rest.multiple = true; rest.hidden = true; rest.className = 'envoi-field'; rest.files = bag.files;
      form.appendChild(rest);
    }
    form.action = button.formAction || form.action;
    form.enctype = 'multipart/form-data';
    HTMLFormElement.prototype.submit.call(form);
  }

  document.addEventListener('submit', function (event) {
    var form = event.target, button = event.submitter;
    if (form.dataset.envoi === '1') { event.preventDefault(); return; }
    if (event.defaultPrevented || !button || !window.DataTransfer) return;
    if (!TARGET.test(new URL(button.formAction || form.action, location.href).pathname)) return;
    var input = form.querySelector('input[type=file][name=video_file]:not(:disabled)');
    var files = input ? Array.prototype.slice.call(input.files || []) : [];
    var videos = files.filter(function (f) { return !STATS.test(f.name); });
    if (!useful(videos)) return;
    event.preventDefault();
    run(form, button, input, videos, files.filter(function (f) { return STATS.test(f.name); }));
  });
  // Retour arrière sur la page restaurée (envoi terminé, puis match refusé) : le formulaire redevient utilisable.
  window.addEventListener('pageshow', function (event) {
    if (!event.persisted) return;
    document.querySelectorAll('form[data-envoi]').forEach(function (form) {
      form.querySelectorAll('button[aria-busy]').forEach(function (b) { busy(b, false); });
      var box = form.querySelector('.upload-progress'); if (box) box.hidden = true;
      reset(form);
    });
  });
})();
