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
    // Enter in a URL field must follow the active source, not the outer upload action.
    if (!event.submitter) {
      event.preventDefault();
      const desktopTarget = $('desktopSource') && $('desktopSource').value === 'file' ? 'desktopFileSubmit' : 'desktopAnalyzeSubmit';
      $('analysisForm').requestSubmit($(mode === 'desktop' ? desktopTarget : $('phoneSource').value === 'link' ? 'phoneLinkSubmit' : 'phoneAnalyzeSubmit'));
    }
  });
})();
