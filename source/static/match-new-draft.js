// P2-1239 : « Nouvelle analyse » refusée par le serveur (fichier de stats illisible, sens de la colonne « Temps » à
// préciser, lien invalide…) : « Revenir au formulaire » ou le bouton retour ramenaient un formulaire VIDE (champs en
// autocomplete="off" : le navigateur ne les restaure pas). Sur téléphone, tout était à retaper. La saisie (sans les
// fichiers, qu'un navigateur ne permet pas de remettre) est gardée dans l'onglet au moment de l'envoi et rétablie
// seulement quand la page d'erreur du serveur a été affichée pour CE formulaire (marque posée par form_error.html).
(() => {
  const form = document.getElementById('analysisForm');
  if (!form) return;
  const DRAFT = 'aquametric.matchNewDraft', FLAG = 'aquametric.formErrorBack', MAX_MS = 2 * 60 * 60 * 1000;
  let store = null;
  try { store = window.sessionStorage; store.getItem(DRAFT); } catch (e) { return; }
  const SKIP = ['file', 'hidden', 'password', 'submit', 'button', 'reset', 'image'];
  // P2-1257 : choix de la source (lien / fichier) sans attribut name, donc non envoyé : sans lui, le retour après un
  // refus (vidéo illisible ou incomplète…) réaffichait le volet « lien » et masquait le champ fichier à rechoisir.
  const UNNAMED = ['desktopSource', 'phoneSource'];
  function fields() {
    const seen = {};
    return [...form.elements].filter(el => (el.name || UNNAMED.includes(el.id)) && el.tagName !== 'BUTTON' && !SKIP.includes(el.type)).map(el => {
      seen[el.name] = (seen[el.name] || 0) + 1;
      return [el.id || `${el.name}#${seen[el.name]}`, el];
    });
  }
  form.addEventListener('submit', () => {
    try {
      const values = {};
      fields().forEach(([key, el]) => {
        values[key] = (el.type === 'checkbox' || el.type === 'radio') ? !!el.checked : el.value;
      });
      const device = document.getElementById('analysisInputDevice');
      store.setItem(DRAFT, JSON.stringify({ path: location.pathname, t: Date.now(), device: device ? device.value : '', values }));
    } catch (e) { /* stockage plein ou interdit : envoi inchangé */ }
  });
  let flag = null, draft = null;
  try {
    flag = JSON.parse(store.getItem(FLAG) || 'null');
    draft = JSON.parse(store.getItem(DRAFT) || 'null');
  } catch (e) { return; }
  if (!flag || !draft || !draft.values) return;
  const fresh = flag.path === location.pathname && draft.path === location.pathname
    && flag.t >= draft.t && flag.t - draft.t < MAX_MS && Date.now() - flag.t < MAX_MS;
  try { store.removeItem(FLAG); store.removeItem(DRAFT); } catch (e) { /* rien */ }
  if (!fresh) return;
  if (draft.device) {
    const modeButton = form.querySelector(`[data-analysis-mode="${draft.device}"]`);
    if (modeButton && modeButton.getAttribute('aria-pressed') !== 'true') modeButton.click();
  }
  let restored = 0;
  const changed = [];
  fields().forEach(([key, el]) => {
    if (!(key in draft.values)) return;
    const value = draft.values[key];
    if (el.type === 'checkbox' || el.type === 'radio') {
      if (el.checked === !!value) return;
      el.checked = !!value;
    } else {
      if (el.tagName === 'SELECT' && ![...el.options].some(option => option.value === value)) return;
      if (el.value === value) return;
      el.value = value;
    }
    if (value) restored += 1;
    changed.push(el);
  });
  // Après toutes les valeurs : les sélecteurs (source téléphone / ordinateur, plage…) réaffichent leurs volets.
  changed.forEach(el => el.dispatchEvent(new Event(el.tagName === 'SELECT' || el.type === 'checkbox' || el.type === 'radio' ? 'change' : 'input', { bubbles: true })));
  const settings = document.getElementById('statsSettings');
  if (settings && changed.some(el => settings.contains(el) && el.value)) settings.open = true;
  if (!restored) return;
  const note = document.createElement('p');
  note.id = 'matchNewDraftRestored';
  note.className = 'mode-note';
  note.setAttribute('role', 'status');
  note.textContent = 'Saisie précédente rétablie (match, liens, réglages). Les fichiers sont à choisir de nouveau : le navigateur ne permet pas de les remettre.';
  form.insertBefore(note, form.firstChild);
})();
