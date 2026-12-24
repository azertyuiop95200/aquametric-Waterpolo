"""Lecture des exports XML d'outils de découpage vidéo (Hudl Sportscode, Nacsport, et formats compatibles).

Pur Python. Un export « timeline » contient des ``<instance>`` : ``start``/``end`` (secondes vidéo), ``code``
(nom du bouton) et des ``<label>`` (``<group>`` = catégorie, ``<text>`` = valeur). Chaque instance devient UNE
ligne CSV dont les colonnes sont les noms de groupe ; la ligne passe ensuite par la même lecture que les CSV
(synonymes d'en-têtes et de vocabulaire, validation, rejets listés) : rien n'est deviné ici.

- ``video_s`` = ``start`` (début de l'action dans la vidéo) ;
- ``code`` = type d'action, sauf si un groupe donne déjà le type (« Action », « Event »…) : il est alors l'équipe
  (bouton par équipe), ou une simple note si l'équipe est aussi donnée par un groupe ;
- deux valeurs différentes dans un même groupe utile (deux joueuses, deux issues) : l'action est rejetée et listée
  (``rejects``) au lieu de choisir ; dans un groupe sans usage statistique, les valeurs sont jointes (« a | b ») ;
- période et chrono ne sont JAMAIS calculés depuis le temps vidéo (le chrono s'arrête à chaque coup de sifflet) :
  sans groupes « Period »/« Clock » (ou un fichier par période nommé « Q1.xml »…), l'import est refusé avec l'explication.
"""
import csv
import io
import math
import re
import xml.etree.ElementTree as ET

MAX_INSTANCES = 5000
MAX_CLIP_S = 60.0  # au-delà : segment (possession, période), pas un clip d'action
CLIP_S = 3.0  # durée à partir de laquelle une action est un clip (contexte avant / après l'action)
STAT_COLUMNS = ('periode', 'chrono', 'equipe', 'joueur', 'joueur2', 'type', 'issue', 'situation', 'video_s',
                'gardienne', '_ecoule', 'x', 'y')
UNUSED_MARKERS = 'repères de période de la timeline non utilisés'
_FORBIDDEN = re.compile(rb'<!(?:DOCTYPE|ENTITY)', re.I)



def _fr(v, spec='g'):
    """Nombre à la française dans les messages (passage 188) : « 12,5 s », pas « 12.5 s »."""
    return format(v, spec).replace('.', ',')

def is_timeline_xml(raw) -> bool:
    """Vrai pour un document XML qui contient des balises ``<instance>`` (export timeline)."""
    head = raw[:4096] if isinstance(raw, (bytes, bytearray)) else str(raw)[:4096].encode('utf-8', 'ignore')
    head = head.lstrip(b'\xef\xbb\xbf').lstrip()
    if not head.startswith(b'<'):
        return False
    sample = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode('utf-8', 'ignore')
    return re.search(rb'<\s*instance[\s>]', sample[:2_000_000], re.I) is not None


def _local(tag):
    return str(tag).rsplit('}', 1)[-1].lower()


def _child_text(node, name):
    for child in node:
        if _local(child.tag) == name:
            return (child.text or '').strip()
    return ''


def _seconds(value):
    try:
        number = float(str(value).replace(',', '.'))
    except ValueError:
        return None
    # P1-293 : « inf » / « 1e999 » = instant illisible comme « nan » (avant : le but entier était rejeté pour
    # « video_s illisible », et un segment de période « Q1 » de fin infinie datait toutes les actions suivantes).
    return number if math.isfinite(number) and number >= 0 else None


def _split_team_button(code, aliases):
    """P2-135 : bouton « Lyon Shot » / « Shot Lyon » / « Lyon - Shot » -> ('A', 'Shot') quand le début ou la fin du nom
    est EXACTEMENT le nom (normalisé) d'une des deux équipes du match ; None sinon (jamais deviné)."""
    from analytics.app_bridge import _norm_name, short_team_name
    words = _norm_name(code).replace(':', ' ').replace('|', ' ').split()
    words = [w for w in words if w not in ('-', '–', '—', '/')]

    def side(part):
        if part in ('a', 'b'):
            return part.upper()
        # P2-1270 : nom de club avec sigle (« LILLE UC Shot », « Shot Granville WP » pour un match « Lille – Granville ») : même
        # lecture que la colonne équipe d'un CSV (P2-1267). Avant : « lille » + type « uc shot », action refusée ou mal lue.
        return (aliases or {}).get(part) or (short_team_name(part, aliases) if aliases else None)

    found = set()
    for cut in range(1, len(words)):
        head, tail = ' '.join(words[:cut]), ' '.join(words[cut:])
        team = side(head)
        if team in ('A', 'B'):
            found.add((team, tail, head))
        team = side(tail)
        if team in ('A', 'B'):
            found.add((team, head, tail))
    # Un nom lu en entier l'emporte sur son seul début / sa seule fin (« Lille Metropole Shot » pour « Lille – Lille Metropole » :
    # B, pas A + type « metropole shot » ; « LILLE UC Shot » : « lille uc », pas « lille » + type « uc shot »). short_team_name
    # n'accepte en plus du nom saisi que des mots génériques de club, jamais un mot d'action.
    found = {f for f in found if not any(len(g[2]) > len(f[2]) and (g[2].startswith(f[2] + ' ') or g[2].endswith(' ' + f[2]))
                                         for g in found)}
    if len(found) != 1:
        return None
    team, action, _ = found.pop()
    return team, action


_TEAM_BARE_CAP = re.compile(r'^(?P<name>.*[^\W\d_])[\s\-–—:]+0*(?P<cap>\d{1,2})$')


def _team_side(text, aliases):
    """'A' / 'B' si ``text`` désigne une équipe du match (nom exact, A / B, ou nom de club avec sigle P2-1267) ; None sinon."""
    from analytics.app_bridge import _norm_name, short_team_name
    key = _norm_name(text)
    if key in ('a', 'b'):
        return key.upper()
    return (aliases or {}).get(key) or (short_team_name(key, aliases) if aliases else None)


# P2-136 : bouton = bonnet de la joueuse (« #7 », « 7 Dupont », « Dupont (7) »), type et équipe donnés par des groupes.
_CAP_BUTTON = re.compile(r'^\s*(?:#|n°|nº|no\.?)?\s*\d{1,2}\b|\(\s*#?\s*\d{1,2}\s*\)\s*$|#\s*\d{1,2}\s*$', re.I)


_XML_DECL = re.compile(rb'^\s*<\?xml[^>]*\?>', re.I)


def _reparse_8bit(data):
    """P2-435 : timeline enregistrée en 8 bits (Windows-1252, 1250…) sans déclaration d'encodage, ou avec une
    déclaration « UTF-8 » fausse : l'analyseur XML refusait le fichier entier (« not well-formed ») dès le premier
    nom accentué. Octets non UTF-8 seulement : décodés comme un CSV (même détection), puis relus. None sinon."""
    body = data.lstrip(b'\xef\xbb\xbf')
    if body[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return None
    try:
        body.decode('utf-8')
        return None  # UTF-8 valide : l'erreur vient de la structure, pas de l'encodage
    except UnicodeDecodeError:
        pass
    from analytics.app_bridge import _decode_bytes
    text = _decode_bytes(_XML_DECL.sub(b'', body, count=1))
    try:
        return ET.fromstring(text.encode('utf-8'))
    except ET.ParseError:
        return None


def _period_starts(markers):
    """P2-691 : repères de période tous COURTS (≤ MAX_CLIP_S : bouton tapé, pas segment tenu), un par période, numéros
    croissants avec le temps vidéo -> [(début, période)] ; sinon None (segments longs, mélange, ordre incohérent,
    prolongation non numérotée : rien n'est daté par l'ordre)."""
    if not markers or any(b - a > MAX_CLIP_S for a, b, _ in markers):
        return None
    ordered = sorted((a, p) for a, _, p in markers)
    if not all(p.isdecimal() for _, p in ordered):
        return None
    numbers = [int(p) for _, p in ordered]
    if any(x >= y for x, y in zip(numbers, numbers[1:])):
        return None
    return ordered


def timeline_to_csv(raw, rejects=None, aliases=None, notices=None, refs=None) -> str:
    """Export XML -> texte CSV (une ligne par instance, triées par début). ValueError si illisible ou vide.

    ``rejects`` (liste) reçoit un message par action écartée pour valeurs contradictoires.
    ``aliases`` (``app_bridge.team_aliases``) : noms d'équipe du match, pour lire un bouton « <équipe> <action> ».
    ``notices`` (liste) reçoit l'avertissement P1-184 quand les actions sont des clips (début = avant l'action).
    ``refs`` (liste) reçoit, pour chaque ligne CSV écrite (dans l'ordre), la référence de l'action dans la timeline
    (« action n° 5, début 12.4 s ») : P1-279, les rejets de l'import la citent au lieu d'un numéro de ligne interne."""
    data = raw if isinstance(raw, (bytes, bytearray)) else str(raw).encode('utf-8')
    if _FORBIDDEN.search(data):
        # DTD / entités : jamais résolues (fichier fabriqué pour saturer le serveur ou lire des fichiers locaux).
        raise ValueError('XML refusé : déclaration DOCTYPE/ENTITY non acceptée — réexporter la timeline sans DTD')
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        root = _reparse_8bit(data)
        if root is None:
            raise ValueError(f'XML illisible ({exc})') from None
    from analytics.app_bridge import _header_map
    instances = [n for n in root.iter() if _local(n.tag) == 'instance']
    if not instances:
        raise ValueError('aucune action (<instance>) dans ce fichier XML')
    if len(instances) > MAX_INSTANCES:
        raise ValueError(f"trop d'actions dans le fichier XML (max {MAX_INSTANCES})")
    rows, groups, clips, markers = [], [], [], []
    from analytics.app_bridge import _norm_name, period_from_name
    spelled = {}  # P1-231 : « Player » / « player » / « Player  » = un seul groupe (1re graphie gardée)
    for number, node in enumerate(instances, start=1):
        start = _seconds(_child_text(node, 'start'))
        values = {}
        notes = []
        for label in node:
            if _local(label.tag) != 'label':
                continue
            group, text = _child_text(label, 'group'), _child_text(label, 'text')
            if not text:
                continue
            if not group:
                notes.append(text)
                continue
            # Avant : deux graphies d'un même groupe faisaient deux colonnes ; la 2e était « non lue » et ses actions
            # rejetées (« periode manquante ») ou comptées sans joueuse / issue.
            group = spelled.setdefault(_norm_name(group), group)
            if group not in groups:
                groups.append(group)
            known = values.setdefault(group, [])
            if text not in known:
                known.append(text)
        code = _child_text(node, 'code')
        end = _seconds(_child_text(node, 'end'))
        period = period_from_name(code) if not values and not notes else None
        if period and start is not None and end is not None and end > start:
            # P2-139 : segment « Q1 » / « 2nd Quarter » couvrant une période : pas une action ; sert à dater les actions.
            markers.append((start, end, period))
            continue
        if period and start is not None and end is not None and end <= start:
            # P2-691 : repère ponctuel « Q2 » (bouton tapé au début de la période, durée nulle) : pas une action non plus.
            markers.append((start, start, period))
            continue
        rows.append((number, start, code, values, notes))
        if start is not None and end is not None and CLIP_S <= end - start <= MAX_CLIP_S:
            clips.append(end - start)
    if notices is not None and clips and len(clips) * 2 >= len(rows):
        # P1-184 : un outil de découpage enregistre des CLIPS (début quelques secondes avant l'action, pour le
        # contexte) : l'instant vidéo importé est le début du clip, pas l'instant du tir — dit, jamais « corrigé ».
        clips.sort()
        notices.append(f"instant vidéo = DÉBUT de chaque clip (durée médiane {clips[len(clips) // 2]:.0f} s) : souvent "
                       "quelques secondes avant l'action ; les sauts vers la vidéo et la reconstitution 3D des tirs "
                       "peuvent être en avance d'autant — à vérifier")
    mapped = _header_map(groups)
    useful = set(STAT_COLUMNS)
    keys = set(mapped.values())
    if 'type' not in keys:
        code_col = 'type'
    elif 'equipe' not in keys:
        code_col = 'equipe'
    else:
        code_col = None  # le bouton n'apporte rien de plus : gardé en note
    # P2-135 : ni groupe équipe ni groupe type, boutons « <équipe> <action> » -> les deux colonnes remplies.
    split = None
    if code_col == 'type' and 'equipe' not in keys:
        split = {code: _split_team_button(code, aliases) for _, _, code, _, _ in rows}
        if not any(split.values()):
            split = None
    # P2-136 : type et équipe déjà donnés par des groupes, aucun groupe joueuse, boutons = bonnets -> colonne joueur.
    codes = [r[2] for r in rows if r[2]]
    cap_button = code_col is None and 'joueur' not in keys and bool(codes) and all(_CAP_BUTTON.search(c) for c in codes)
    from analytics.app_bridge import split_cap_name
    # P2-1270 : type donné par un groupe, aucun groupe équipe ni joueuse, boutons = joueuse d'une équipe (« LILLE UC #7 »,
    # « Granville 4 », « 7 - Lille ») -> équipe ET bonnet. Le nom doit désigner une équipe du match ; un bouton qui est déjà un
    # nom d'équipe entier (« Nice 2 » quand c'est l'équipe saisie) reste une équipe. Avant : action refusée (« équipe
    # « LILLE UC #7 » : ni A / B… »).
    team_cap = None
    if code_col == 'equipe' and 'joueur' not in keys and aliases:
        team_cap = {}
        for c in set(codes):
            if _team_side(c, aliases):
                continue
            cap, name = split_cap_name(c)
            bare = _TEAM_BARE_CAP.match(c.strip()) if not name else None
            if bare:  # « Granville 4 » : bonnet nu après le nom (lu seulement si le nom est celui d'une équipe du match)
                cap, name = str(int(bare.group('cap'))), bare.group('name')
            side_ = _team_side(name, aliases) if name and cap and cap.isdecimal() else None
            if side_:
                team_cap[c] = (side_, cap)
        team_cap = team_cap or None
    note_group = next((g for g in groups if mapped.get(g) == 'note'), None)
    period_group = next((g for g in groups if mapped.get(g) == 'periode'), None)
    marker_period = {}
    starts_mode = _period_starts(markers)
    if markers:
        from analytics.app_bridge import _period_label
        contradictions = []
        for number, start, _, values, _ in rows:
            if start is None:
                continue
            if starts_mode:
                # P2-691 : repères COURTS seulement, périodes croissantes dans le temps vidéo : chaque repère ouvre sa
                # période jusqu'au repère suivant (ordre des repères posés par le codeur, jamais un calcul de durée).
                inside = {p for a, p in starts_mode if a <= start}
                inside = {max(inside, key=int)} if inside else set()
            else:
                inside = {p for a, b, p in markers if a <= start <= b}
            labelled = values.get(period_group) if period_group else None
            if labelled:
                # Libellé « Period » de l'action : il fait foi, mais s'il contredit le segment de période qui
                # l'englobe, l'un des deux est faux — dit, jamais tranché ici.
                said = _period_label(labelled[0]) if len(labelled) == 1 else None
                if len(inside) == 1 and said and said.isdecimal() and said != next(iter(inside)):
                    contradictions.append((start, said, next(iter(inside))))
                continue
            if len(inside) == 1:
                marker_period[number] = inside.pop()
        if notices is not None and contradictions:
            n = len(contradictions)
            first = contradictions[0]
            notices.append(f"{n} action{'s' if n > 1 else ''} dont le libellé de période contredit le segment de période "
                           f"de la timeline (ex. début {_fr(first[0])} s : libellé {first[1]}, segment {first[2]}) — "
                           "le libellé de l'action est gardé, à vérifier")
        if notices is not None and not marker_period and not period_group and any(r[1] is not None for r in rows):
            # P2-692 : repères présents mais aucune action datée : dit pourquoi (avant : consigne générique « ajouter
            # des groupes Period », alors que le codeur avait posé des repères). Rien n'est deviné.
            seen = ', '.join(f'{p} à {_fr(a)} s' for a, _, p in sorted(markers)[:6])
            why = ('numéros de période dans le désordre par rapport au temps vidéo'
                   if all(b - a <= MAX_CLIP_S for a, b, _ in markers) else
                   'aucune action ne commence à l\'intérieur d\'un segment de période')
            notices.append(f"{UNUSED_MARKERS} ({seen}) : {why} — corriger les repères dans la timeline (un repère par "
                           "période, posé à son début, ou un segment couvrant toute la période)")
        if notices is not None and marker_period and starts_mode:
            n = len(marker_period)
            notices.append(f"{n} action{'s' if n > 1 else ''} sans période datée{'s' if n > 1 else ''} par les repères de "
                           f"début de période de la timeline ({', '.join(p for _, p in starts_mode)} : chaque repère "
                           "ouvre sa période jusqu'au suivant) — à vérifier si un repère a été posé en retard")
        elif notices is not None and marker_period:
            n = len(marker_period)
            notices.append(f"{n} action{'s' if n > 1 else ''} sans période datée{'s' if n > 1 else ''} par les segments "
                           f"de période de la timeline ({', '.join(sorted({p for *_, p in markers}))}) — à vérifier si un segment déborde")
    header = list(groups)
    extra = [c for c in ('video_s', 'periode' if marker_period and not period_group else None, code_col, 'equipe' if split else None, 'joueur' if cap_button or team_cap else None, 'note')
             if c and c not in keys]
    header += extra
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(header)
    rows.sort(key=lambda r: (r[1] is None, r[1] or 0.0))
    for number, start, code, values, notes in rows:
        clash = [g for g, v in values.items() if len(v) > 1 and mapped.get(g) in useful]
        if clash:
            if rejects is not None:
                where = '' if start is None else f' (début {_fr(start)} s)'
                rejects.append(f"action n° {number}{where} : plusieurs valeurs pour « {clash[0]} » "
                               f"({', '.join(values[clash[0]])[:60]}) — à corriger dans la timeline")
            continue
        line = {g: ' | '.join(values.get(g, [])) for g in groups}
        if 'video_s' in extra:
            line['video_s'] = '' if start is None else f'{start:.3f}'.rstrip('0').rstrip('.')
        note_parts = list(notes)
        if number in marker_period:
            line[period_group or 'periode'] = marker_period[number]
        if split is not None:
            team, action = split.get(code) or ('', code)
            line['type'], line['equipe'] = action, team
        elif team_cap is not None and code in team_cap:
            line['equipe'], line['joueur'] = team_cap[code]
        elif cap_button and code:
            cap, name = split_cap_name(code)
            line['joueur'] = cap
            if name:
                note_parts.insert(0, name)
        elif code_col and code_col in extra:
            line[code_col] = code
        elif code:
            note_parts.insert(0, code)
        if 'note' in extra:
            line['note'] = ' ; '.join(note_parts)[:200]
        elif note_parts and note_group:
            # Un groupe « Note » existe déjà : le bouton et les libellés sans groupe y sont ajoutés, pas perdus.
            line[note_group] = ' ; '.join(p for p in note_parts + [line.get(note_group, '')] if p)[:200]
        writer.writerow([line.get(c, '') for c in header])
        if refs is not None:
            refs.append(f'action n° {number}' + ('' if start is None else f', début {_fr(start)} s'))
    return out.getvalue()
