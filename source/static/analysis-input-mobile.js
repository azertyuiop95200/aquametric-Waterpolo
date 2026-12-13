(() => {
  const $ = id => document.getElementById(id);
  if (!$('analysisForm')) return;
  const desktopButton = $('desktopAnalysisMode'), phoneButton = $('phoneAnalysisMode');
  const desktopUrl = $('desktopVideoUrl'), phoneUrl = $('phoneVideoUrl'), phoneFile = $('phoneVideoFile');
  let mode = 'desktop';
  function syncSource() {
    const desktop = mode === 'desktop', link = !desktop && $('phoneSource').value === 'link';
    const desktopLink = desktop && (!$('desktopSource') || $('desktopSource').value === 'link');
    const desktopFile = desktop && !desktopLink, desktopFileInput = $('desktopVideoFile');
    desktopUrl.disabled = !desktopLink; desktopUrl.required = desktopLink;
    phoneUrl.disabled = !link; phoneUrl.required = link;
    if ($('desktopExtraUrls')) $('desktopExtraUrls').disabled = !desktopLink;
    if ($('phoneExtraUrls')) $('phoneExtraUrls').disabled = !link;
    phoneFile.disabled = desktop || link; phoneFile.required = !desktop && !link;
    if (desktopFileInput) { desktopFileInput.disabled = !desktopFile; desktopFileInput.required = desktopFile; }
    if ($('desktopLinkPanel')) $('desktopLinkPanel').hidden = !desktopLink;
    if ($('desktopFilePanel')) $('desktopFilePanel').hidden = !desktopFile;
    if ($('desktopFileSubmit')) $('desktopFileSubmit').disabled = !desktopFile;
    $('phoneLinkPanel').hidden = !link; $('phoneFilePanel').hidden = desktop || link;
    $('desktopAnalyzeSubmit').disabled = !desktopLink; $('phoneLinkSubmit').disabled = !link;
    $('phoneAnalyzeSubmit').disabled = desktop || link;
    $('scopeMode').disabled = !desktopLink;
    document.querySelectorAll('#scopeManual input').forEach(input => { input.disabled = !desktopLink; });
  }
  function selectMode(value) {
    mode = value; const desktop = mode === 'desktop';
    $('analysisInputDevice').value = mode;
    desktopButton.classList.toggle('active', desktop); phoneButton.classList.toggle('active', !desktop);
    desktopButton.setAttribute('aria-pressed', String(desktop)); phoneButton.setAttribute('aria-pressed', String(!desktop));
    $('desktopModePanel').classList.toggle('active', desktop); $('phoneModePanel').classList.toggle('active', !desktop);
    syncSource();
  }
  desktopButton.addEventListener('click', () => selectMode('desktop'));
  phoneButton.addEventListener('click', () => selectMode('phone'));
  $('phoneSource').addEventListener('change', syncSource);
  if ($('desktopSource')) $('desktopSource').addEventListener('change', syncSource);
  $('scopeMode').addEventListener('change', () => { $('scopeManual').hidden = !['multiple', 'manual'].includes($('scopeMode').value); });
  const mobileLike = window.matchMedia('(max-width: 700px)').matches || /Android|iPhone|iPad|iPod/i.test(navigator.userAgent || '');
  selectMode(mobileLike ? 'phone' : 'desktop');
  $('analysisForm').addEventListener('submit', event => {
    // P2-337 : un seul envoi par chargement de page (double clic = deux matchs identiques et deux analyses).
    if ($('analysisForm').dataset.sending === '1') { event.preventDefault(); return; }
    // Enter in a URL field must follow the active source, not the outer upload action.
    // P2-219 : fichiers de stats choisis + bouton du lien (formulaire url-encodé) = fichiers jamais envoyés, en
    // silence. Le bouton des statistiques enregistre aussi le lien YouTube : on lui confie l'envoi.
    const statsFiles = $('statsFilesInput');
    const linkButtons = ['desktopAnalyzeSubmit', 'phoneLinkSubmit'];
    if (event.submitter && linkButtons.includes(event.submitter.id) && statsFiles && statsFiles.files && statsFiles.files.length) {
      event.preventDefault();
      const submitter = event.submitter;
      const keepFiles = window.confirm('Des fichiers de statistiques sont choisis : créer le match depuis ces fichiers en gardant le lien YouTube ? (Annuler : enregistrer le lien seul, sans les fichiers.)');
      if (!keepFiles) { statsFiles.value = ''; statsFiles.dispatchEvent(new Event('change')); }  // P2-385 : cases d'inversion retirées
      // Hors de l'événement en cours : un requestSubmit pendant « submit » est ignoré par le navigateur.
      setTimeout(() => $('analysisForm').requestSubmit(keepFiles ? $('statsFilesSubmit') : submitter), 0);
      return;
    }
    if (!event.submitter) {
      event.preventDefault();
      const desktopTarget = $('desktopSource') && $('desktopSource').value === 'file' ? 'desktopFileSubmit' : 'desktopAnalyzeSubmit';
      $('analysisForm').requestSubmit($(mode === 'desktop' ? desktopTarget : $('phoneSource').value === 'link' ? 'phoneLinkSubmit' : 'phoneAnalyzeSubmit'));
      return;
    }
    if (event.defaultPrevented) return;
    $('analysisForm').dataset.sending = '1';
    const button = event.submitter;
    if (button) {
      button.setAttribute('aria-busy', 'true');
      button.dataset.idleLabel = button.textContent;
      // Après la construction des données envoyées : le bouton reste celui qui a déclenché l'envoi.
      setTimeout(() => { button.textContent = 'Envoi en cours…'; }, 0);
    }
  });
  // Retour arrière (page restaurée depuis le cache du navigateur) : le formulaire redevient utilisable.
  window.addEventListener('pageshow', () => {
    delete $('analysisForm').dataset.sending;
    document.querySelectorAll('#analysisForm [aria-busy="true"]').forEach(button => {
      button.removeAttribute('aria-busy');
      if (button.dataset.idleLabel) button.textContent = button.dataset.idleLabel;
    });
  });
})();
