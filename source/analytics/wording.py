"""Accord du rapport statistique avec la catégorie du match (P2-213).

Le rapport est rédigé au féminin (« Buteuse », « gardienne », « joueuses »). Pour un match masculin, ces noms
étaient affichés tels quels (« Liste des buts … Buteuse » sous un match « Hommes »). ``masculinize_html`` réécrit
seulement le texte VISIBLE (nœuds texte et attributs ``title`` / ``aria-label``) : balises, identifiants, classes,
scripts, styles et noms de colonnes cités entre guillemets (« gardienne ») restent inchangés, les fichiers importés
gardant les mêmes en-têtes quelle que soit la catégorie.

Ordre : expressions avec article ou adjectif accordé (« de la joueuse » → « du joueur », « toutes les joueuses » →
« tous les joueurs », « une joueuse exclue » → « un joueur exclu »), puis les noms seuls.
"""
import re

# Noms féminins → masculins (singulier ; le pluriel ajoute « s » des deux côtés).
NOUNS = {
    'joueuse': 'joueur', 'buteuse': 'buteur', 'gardienne': 'gardien', 'passeuse': 'passeur', 'tireuse': 'tireur',
    'défenseuse': 'défenseur', 'attaquante': 'attaquant', 'ailière': 'ailier', 'remplaçante': 'remplaçant',
    'partenaire': 'partenaire',  # épicène : seul l'article change (« une partenaire libre » → « un partenaire libre »)
    # P3-583 : la joueuse fautive / provocatrice d'une faute (colonne « Fautive » de la table des exclusions) ;
    # « équipe fautive » (adjectif accordé avec équipe) reste au féminin, voir _ADJ_OF_TEAM.
    'fautive': 'fautif', 'provocatrice': 'provocateur', 'émettrice': 'émetteur', 'receveuse': 'receveur',
}
# « l'équipe fautive », « quelle équipe est fautive » : adjectif de l'équipe, jamais accordé au masculin.
_ADJ_OF_TEAM = re.compile(r'[ée]quipes?\s+(?:(?:est|sont|était|reste)\s+)?$', re.IGNORECASE)
_NOUN_RE = '|'.join(sorted((re.escape(k) for k in NOUNS if ' ' not in k), key=len, reverse=True))
# Déterminants / adjectifs placés avant le nom et accordés avec lui.
BEFORE = {'une même': 'un même', 'la même': 'le même', 'la': 'le', 'une': 'un', 'cette': 'ce', 'aucune': 'aucun', 'seule': 'seul', 'meilleure': 'meilleur',
          'première': 'premier', 'dernière': 'dernier', 'nouvelle': 'nouveau', 'toutes': 'tous', 'quelle': 'quel'}
# Adjectifs / participes placés juste après le nom.
AFTER = {'exclue': 'exclu', 'seule': 'seul', 'identifiée': 'identifié', 'saisie': 'saisi', 'comprise': 'compris',
         'codée': 'codé', 'retenue': 'retenu', 'isolée': 'isolé', 'adverse': 'adverse', 'entrée': 'entré',
         'sortie': 'sorti', 'concernée': 'concerné', 'inconnue': 'inconnu', 'absente': 'absent', 'libre': 'libre',
         'renseignée': 'renseigné', 'attribuée': 'attribué', 'la plus dangereuse': 'le plus dangereux', 'comptée': 'compté', 'comptées': 'comptés', 'la même': 'le même', 'exclues': 'exclus', 'identifiées': 'identifiés', 'codées': 'codés', 'concernées': 'concernés',
         'décisive': 'décisif', 'décisives': 'décisifs',  # P3-585 : « passeuse décisive » -> « passeur décisif »
         'suivie': 'suivi', 'suivies': 'suivis'}  # P3-636 : « joueuses suivies par image » (état du suivi vidéo)

_W = r'(?<![\w-])'  # début de mot (« d’une joueuse » : l'apostrophe sépare bien les mots)
_E = r'(?![\w-])'


def _case(src, dst):
    if src.isupper() and len(src) > 1:
        return dst.upper()
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


def _noun(word):
    low = word.lower()
    plural = low.endswith('s') and low[:-1] in NOUNS
    base = low[:-1] if plural else low
    return _case(word, NOUNS[base] + ('s' if plural else ''))


_PHRASE = re.compile(
    _W + r'(?:(?P<prep>de|à|De|À)\s+la\s+|(?P<before>' + '|'.join(BEFORE) + r'|' +
    '|'.join(w.capitalize() for w in BEFORE) + r')\s+(?P<les>(?:les|ses|leurs|nos|vos|ces)\s+)?)?'
    r'(?P<noun>(?:' + _NOUN_RE + r')s?)' + _E +
    r'(?P<after>\s+(?:(?:est|soit|reste|peut être|n’est pas|n\'est pas)\s+)?(?:' + '|'.join(AFTER) + r'))?' + _E,
    re.IGNORECASE)


def _phrase(m):
    if (m.group('noun').lower().startswith(('fautive', 'provocatrice')) and not m.group('prep') and not m.group('before')
            and _ADJ_OF_TEAM.search(m.string[max(0, m.start() - 30):m.start()])):
        return m.group(0)
    out = ''
    if m.group('prep'):
        prep = m.group('prep')
        out = _case(prep, 'du' if prep.lower() == 'de' else 'au') + ' '
    elif m.group('before'):
        b = m.group('before')
        out = _case(b, BEFORE[b.lower()]) + ' ' + (m.group('les') or '')
    out += _noun(m.group('noun'))
    if m.group('after'):
        adj = m.group('after')
        word = next(k for k in sorted(AFTER, key=len, reverse=True) if adj.lower().endswith(k))
        out += adj[:len(adj) - len(word)] + _case(adj[len(adj) - len(word):], AFTER[word])
    return out


_QUOTED = re.compile(r'«\s?[\w’\'-]+\s?»')


# P3-583 : « #11 – exclue pour le reste du match », « Alpha #4, exclue à P4 03:09 », « alors qu'elle est exclue » :
# toujours la joueuse (le nom n'est pas écrit, seul le bonnet) -> accordé au masculin.
_EXCLUE_PLAYER = re.compile(r"((?:qu['’]elle est\s+)?)(?<![\w-])exclue(s?)(?=\s+(?:pour le reste du match|à\s+(?:P\d|TAB|\d)))")
_EXCLUE = re.compile(r"(?<![\w-])([lL](?:['’]|&#39;|&#x27;|&apos;))exclue(s?)(?![\w-])")  # HTML échappé compris


def masculinize_text(text):
    """Accorde un texte libre au masculin ; les mots cités seuls entre guillemets (« gardienne ») restent tels quels."""
    if not text:
        return text
    text = _EXCLUE.sub(lambda m: m.group(1) + 'exclu' + m.group(2), text)  # « la rentrée de l'exclue » (le joueur exclu)
    text = _EXCLUE_PLAYER.sub(lambda m: (m.group(1) and m.group(1).replace('elle', 'il')) + 'exclu' + m.group(2), text)
    parts, last = [], 0
    for q in _QUOTED.finditer(text):
        parts.append(_PHRASE.sub(_phrase, text[last:q.start()]))
        parts.append(q.group(0))
        last = q.end()
    parts.append(_PHRASE.sub(_phrase, text[last:]))
    return ''.join(parts)


_TOKENS = re.compile(r'(<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->|<[^>]*>)', re.S | re.I)
_ATTR = re.compile(r'(\b(?:title|aria-label|alt|placeholder)=)(["\'])(.*?)\2', re.S | re.I)


def masculinize_html(html):
    """Réécrit le texte visible d'une page HTML au masculin (balises, scripts et styles intacts)."""
    if not html:
        return html
    out = []
    for i, chunk in enumerate(_TOKENS.split(html)):
        if i % 2 == 0:
            out.append(masculinize_text(chunk))
        elif chunk[:7].lower() in ('<script', '<style') or chunk.startswith('<!--'):
            out.append(chunk)
        else:
            out.append(_ATTR.sub(lambda m: m.group(1) + m.group(2) + masculinize_text(m.group(3)) + m.group(2), chunk))
    return ''.join(out)
