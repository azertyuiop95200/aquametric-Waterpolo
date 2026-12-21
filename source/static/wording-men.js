/* P3-585 : textes produits dans le navigateur accordés au masculin pour un match masculin.
 *
 * Les pages GET /matches/{id}/… d'un match masculin sont réécrites côté serveur (analytics/wording.py,
 * services/match_wording_middleware.py), mais les textes écrits ensuite par JavaScript (tableau des actions de la page
 * de codage, messages, invites prompt / confirm) restaient au féminin (« passeuse décisive #7 retirée », « Bonnet de la
 * joueuse pour cette action »). Ce script — injecté par le middleware seulement sur ces pages — applique les MÊMES règles
 * (port fidèle de analytics/wording.masculinize_text, vérifié par tests/test_wording_men_js_p3_585.py) :
 *   - aux nœuds texte et attributs title / aria-label / alt / placeholder ajoutés ou modifiés (hors script, style,
 *     aside, textarea) ;
 *   - au message de prompt / confirm / alert (jamais à la valeur proposée ni à la réponse).
 * Page de codage : si la catégorie choisie n'est plus « hommes », plus aucune réécriture.
 */
(function (root) {
  'use strict';
  var NOUNS = {
    'joueuse': 'joueur', 'buteuse': 'buteur', 'gardienne': 'gardien', 'passeuse': 'passeur', 'tireuse': 'tireur',
    'défenseuse': 'défenseur', 'attaquante': 'attaquant', 'ailière': 'ailier', 'remplaçante': 'remplaçant',
    'partenaire': 'partenaire',
    'fautive': 'fautif', 'provocatrice': 'provocateur', 'émettrice': 'émetteur', 'receveuse': 'receveur'
  };
  // Même ordre que le dictionnaire Python (l'alternance prend la première branche qui convient).
  var BEFORE = [['une même', 'un même'], ['la même', 'le même'], ['la', 'le'], ['une', 'un'], ['cette', 'ce'],
    ['aucune', 'aucun'], ['seule', 'seul'], ['meilleure', 'meilleur'], ['première', 'premier'], ['dernière', 'dernier'],
    ['nouvelle', 'nouveau'], ['toutes', 'tous'], ['quelle', 'quel']];
  var AFTER = [['exclue', 'exclu'], ['seule', 'seul'], ['identifiée', 'identifié'], ['saisie', 'saisi'],
    ['comprise', 'compris'], ['codée', 'codé'], ['retenue', 'retenu'], ['isolée', 'isolé'], ['adverse', 'adverse'],
    ['entrée', 'entré'], ['sortie', 'sorti'], ['concernée', 'concerné'], ['inconnue', 'inconnu'], ['absente', 'absent'],
    ['libre', 'libre'], ['renseignée', 'renseigné'], ['attribuée', 'attribué'], ['la plus dangereuse', 'le plus dangereux'],
    ['comptée', 'compté'], ['comptées', 'comptés'], ['la même', 'le même'], ['exclues', 'exclus'],
    ['identifiées', 'identifiés'], ['codées', 'codés'], ['concernées', 'concernés'],
    ['décisive', 'décisif'], ['décisives', 'décisifs'], ['suivie', 'suivi'], ['suivies', 'suivis']];
  var BEFORE_MAP = {}, AFTER_MAP = {};
  BEFORE.forEach(function (p) { BEFORE_MAP[p[0]] = p[1]; });
  AFTER.forEach(function (p) { AFTER_MAP[p[0]] = p[1]; });
  var AFTER_BY_LEN = AFTER.map(function (p) { return p[0]; }).sort(function (a, b) { return b.length - a.length; });

  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }
  var WC = '[\\p{L}\\p{N}\\p{M}_-]';  // \w de Python (Unicode) + tiret
  var W = '(?<!' + WC + ')', E = '(?!' + WC + ')';
  var NOUN_RE = Object.keys(NOUNS).filter(function (k) { return k.indexOf(' ') < 0; })
    .sort(function (a, b) { return b.length - a.length; }).map(esc).join('|');
  var BEFORE_RE = BEFORE.map(function (p) { return esc(p[0]); }).concat(BEFORE.map(function (p) { return esc(cap(p[0])); })).join('|');
  var AFTER_RE = AFTER.map(function (p) { return esc(p[0]); }).join('|');
  var PHRASE = new RegExp(W + '(?:(?<prep>de|à|De|À)\\s+la\\s+|(?<before>' + BEFORE_RE + ')\\s+(?<les>(?:les|ses|leurs|nos|vos|ces)\\s+)?)?'
    + '(?<noun>(?:' + NOUN_RE + ')s?)' + E
    + '(?<after>\\s+(?:(?:est|soit|reste|peut être|n’est pas|n\'est pas)\\s+)?(?:' + AFTER_RE + '))?' + E, 'giu');
  var ADJ_OF_TEAM = /[ée]quipes?\s+(?:(?:est|sont|était|reste)\s+)?$/iu;
  var QUOTED = new RegExp('«\\s?[\\p{L}\\p{N}\\p{M}_’\'-]+\\s?»', 'gu');
  var EXCLUE_PLAYER = new RegExp("((?:qu['’]elle est\\s+)?)" + W + "exclue(s?)(?=\\s+(?:pour le reste du match|à\\s+(?:P\\d|TAB|\\d)))", 'gu');
  var EXCLUE = new RegExp(W + "([lL](?:['’]|&#39;|&#x27;|&apos;))exclue(s?)" + E, 'gu');

  function isUpper(s) { return s.toUpperCase() === s && s.toLowerCase() !== s; }
  function caseLike(src, dst) {
    if (isUpper(src) && Array.from(src).length > 1) return dst.toUpperCase();
    var c = src.charAt(0);
    if (c && isUpper(c)) return cap(dst);
    return dst;
  }
  function noun(word) {
    var low = word.toLowerCase();
    var plural = low.slice(-1) === 's' && Object.prototype.hasOwnProperty.call(NOUNS, low.slice(0, -1));
    var base = plural ? low.slice(0, -1) : low;
    return caseLike(word, NOUNS[base] + (plural ? 's' : ''));
  }
  function phrase(str) {
    return str.replace(PHRASE, function () {
      var args = Array.prototype.slice.call(arguments);
      var g = args[args.length - 1], offset = args[args.length - 3], whole = args[0];
      var low = g.noun.toLowerCase();
      if ((low.indexOf('fautive') === 0 || low.indexOf('provocatrice') === 0) && !g.prep && !g.before
          && ADJ_OF_TEAM.test(str.slice(Math.max(0, offset - 30), offset))) return whole;
      var out = '';
      if (g.prep) out = caseLike(g.prep, g.prep.toLowerCase() === 'de' ? 'du' : 'au') + ' ';
      else if (g.before) out = caseLike(g.before, BEFORE_MAP[g.before.toLowerCase()]) + ' ' + (g.les || '');
      out += noun(g.noun);
      if (g.after) {
        var adj = g.after, al = adj.toLowerCase();
        var w = AFTER_BY_LEN.filter(function (k) { return al.slice(-k.length) === k; })[0];
        out += adj.slice(0, adj.length - w.length) + caseLike(adj.slice(adj.length - w.length), AFTER_MAP[w]);
      }
      return out;
    });
  }
  function masculinizeText(text) {
    if (!text) return text;
    text = text.replace(EXCLUE, function (m, a, s) { return a + 'exclu' + s; });
    text = text.replace(EXCLUE_PLAYER, function (m, a, s) { return (a ? a.replace('elle', 'il') : a) + 'exclu' + s; });
    var parts = [], last = 0, q;
    QUOTED.lastIndex = 0;
    while ((q = QUOTED.exec(text)) !== null) {
      parts.push(phrase(text.slice(last, q.index)));
      parts.push(q[0]);
      last = q.index + q[0].length;
    }
    parts.push(phrase(text.slice(last)));
    return parts.join('');
  }
  var api = { masculinizeText: masculinizeText };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }
  root.AquaMetricWordingMen = api;

  var doc = root.document;
  if (!doc) return;
  function active() {
    var cat = doc.getElementById('cat');  // page de codage : catégorie modifiable sur place
    return !(cat && cat.tagName === 'SELECT' && cat.value && cat.value !== 'hommes');
  }
  var SKIP = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, ASIDE: 1, NOSCRIPT: 1 };
  var ATTRS = ['title', 'aria-label', 'alt', 'placeholder'];
  function skipped(node) {
    for (var n = node; n && n.nodeType === 1; n = n.parentNode) if (SKIP[n.tagName]) return true;
    return false;
  }
  function fixText(t) {
    if (!t.nodeValue || skipped(t.parentNode)) return;
    var v = masculinizeText(t.nodeValue);
    if (v !== t.nodeValue) t.nodeValue = v;
  }
  function fixAttrs(el) {
    if (skipped(el)) return;
    ATTRS.forEach(function (a) {
      var v = el.getAttribute(a);
      if (v) { var m = masculinizeText(v); if (m !== v) el.setAttribute(a, m); }
    });
  }
  function fixTree(node) {
    if (node.nodeType === 3) { fixText(node); return; }
    if (node.nodeType !== 1 || SKIP[node.tagName]) return;
    fixAttrs(node);
    var walker = doc.createTreeWalker(node, 5 /* éléments + texte */, null);
    for (var n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n.nodeType === 3) fixText(n); else fixAttrs(n);
    }
  }
  ['prompt', 'confirm', 'alert'].forEach(function (name) {
    var orig = root[name];
    if (typeof orig !== 'function') return;
    root[name] = function (message) {
      var args = Array.prototype.slice.call(arguments);
      if (active() && typeof message === 'string') args[0] = masculinizeText(message);
      return orig.apply(root, args);
    };
  });
  function start() {
    if (active() && doc.body) fixTree(doc.body);
    if (typeof MutationObserver === 'undefined' || !doc.body) return;
    new MutationObserver(function (records) {
      if (!active()) return;
      records.forEach(function (r) {
        if (r.type === 'characterData') fixText(r.target);
        else if (r.type === 'attributes') fixAttrs(r.target);
        else r.addedNodes.forEach(fixTree);
      });
    }).observe(doc.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', start); else start();
})(typeof window !== 'undefined' ? window : this);
