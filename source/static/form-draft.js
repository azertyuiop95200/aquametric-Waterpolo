// P2-1241 : import de stats d'un match EXISTANT (page résultat, page de codage) refusé par le serveur (sens de la
// colonne « Temps » à préciser, fichier illisible…) : « Revenir au formulaire » rechargeait la page avec le volet
// d'import refermé (page résultat longue, sur téléphone) et les réglages remis à zéro (mode, notre équipe, équipe
// des fichiers, sens du temps). Même principe que static/match-new-draft.js (P2-1239) pour tout formulaire marqué
// data-form-draft : saisie gardée dans l'onglet à l'envoi (jamais les fichiers), rétablie UNE fois et seulement
// quand la page d'erreur du serveur a été affichée pour cette page (marque posée par form_error.html).
// P2-1248 : aussi les liens YouTube des parties (page de codage, #ytPartsSave).
(() => {
  const DRAFT = 'aquametric.formDraft', FLAG = 'aquametric.formErrorBack', MAX_MS = 2 * 60 * 60 * 1000;
  let store = null;
  try { store = window.sessionStorage; store.getItem(DRAFT); } catch (e) { return; }
  const SKIP = ['file', 'hidden', 'password', 'submit', 'button', 'reset', 'image'];
  function fields(form) {
    const seen = {};
    return [...form.elements].filter(el => el.name && el.tagName !== 'BUTTON' && !SKIP.includes(el.type)).map(el => {
      seen[el.name] = (seen[el.name] || 0) + 1;
      return [`${el.name}#${seen[el.name]}`, el];
    });
  }
  // Tout envoi de la page remplace le brouillon : un formulaire non marqué l'efface (jamais de saisie d'un autre
  // formulaire rétablie à tort après sa propre erreur).
  document.addEventListener('submit', event => {
    const form = event.target;
    // Envoi annulé (confirmation refusée) : rien n'est parti. Exception : l'envoi par morceaux des vidéos
    // (resumable-upload.js) annule l'envoi natif pour le faire lui-même (data-envoi="1") — le formulaire part bien.
    if (event.defaultPrevented && !(form instanceof HTMLFormElement && form.dataset.envoi === '1')) return;
    try {
      if (!(form instanceof HTMLFormElement) || !form.id || !form.hasAttribute('data-form-draft')) {
        store.removeItem(DRAFT);
        return;
      }
      const values = {};
      fields(form).forEach(([key, el]) => {
        values[key] = (el.type === 'checkbox' || el.type === 'radio') ? !!el.checked : el.value;
      });
      store.setItem(DRAFT, JSON.stringify({ path: location.pathname, form: form.id, t: Date.now(), values }));
    } catch (e) { /* stockage plein ou interdit : envoi inchangé */ }
  });
  let flag = null, draft = null;
  try {
    flag = JSON.parse(store.getItem(FLAG) || 'null');
    draft = JSON.parse(store.getItem(DRAFT) || 'null');
  } catch (e) { return; }
  if (!flag || !draft || !draft.values || !draft.form) return;
  const fresh = flag.path === location.pathname && draft.path === location.pathname
    && flag.t >= draft.t && flag.t - draft.t < MAX_MS && Date.now() - flag.t < MAX_MS;
  if (!fresh) return;
  const form = document.getElementById(draft.form);
  if (!form || !form.hasAttribute('data-form-draft')) return;
  try { store.removeItem(FLAG); store.removeItem(DRAFT); } catch (e) { /* rien */ }
  const changed = [];
  fields(form).forEach(([key, el]) => {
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
    changed.push(el);
  });
  changed.forEach(el => el.dispatchEvent(new Event(el.tagName === 'SELECT' || el.type === 'checkbox' || el.type === 'radio' ? 'change' : 'input', { bubbles: true })));
  // Le formulaire est rouvert et montré, même si aucune valeur n'avait été changée : c'est lui qu'il faut renvoyer.
  for (let node = form.parentElement; node; node = node.parentElement) {
    if (node.tagName === 'DETAILS') node.open = true;
  }
  const note = document.createElement('p');
  note.id = 'formDraftRestored';
  note.className = 'mode-note';
  note.setAttribute('role', 'status');
  // P2-1248 : formulaire sans fichier (liens YouTube des parties…) : pas d'avis « fichiers à choisir ».
  const hasFile = !!form.querySelector('input[type=file]');
  note.textContent = hasFile
    ? (changed.length ? 'Réglages de l’envoi précédent rétablis. ' : '')
      + 'Fichiers à choisir de nouveau (le navigateur ne permet pas de les remettre), puis renvoyer.'
    : 'Saisie de l’envoi précédent rétablie : corriger le point signalé, puis renvoyer.';
  form.insertBefore(note, form.firstChild);
  try { form.scrollIntoView({ block: 'center' }); } catch (e) { /* rien */ }
})();
