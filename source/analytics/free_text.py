"""P2-936 : notes tapées ou collées d'un téléphone, sans tableau (« Q1 7:30 Granville 5 But », « 5 Ana : 3 buts, 5 tirs ») -> tableau lisible par l'import.

Avant : fichier refusé. Texte rendu seulement si la forme est sûre ; une ligne de journal non comprise reste dans le tableau avec ses mots, elle est
donc refusée et listée par l'import, jamais devinée ni perdue en silence."""
import csv
import io
import re
from functools import lru_cache

_CLOCK = re.compile(r"(?<![\d:])(\d{1,2})\s?[:'’h]\s?(\d{2})(?![\d:])")
_PERIOD = re.compile(r"(?:(?:q|p|qt|quart(?:[- ]temps)?|p[ée]riode)\s?\.?\s?([1-4])|([1-4])\s?(?:er|[èe]me|e)\s+(?:quart(?:[- ]temps)?|qt|p[ée]riode))(?![\w:])", re.I)
_CAP = re.compile(r"(?<![\w:/.,])(?:n\s?[°ºo]\s?|#)?(\d{1,2})(?![\w:/%]|[.,]\d)", re.I)
_BULLET = re.compile(r"^\s*(?:[-–—•*·▪●>]+\s+)?")
_DATE = re.compile(r"\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?")
# Messagerie recopiée : « [20/12/2026 18:03] Marie: », « 20/12/2026 18:03 - Marie: »
_CHAT = re.compile(r"^\u200e?\[?\d{1,2}[/.]\d{1,2}[/.]\d{2,4},?(?: à)? \d{1,2}:\d{2}(?::\d{2})?\]?(?: -)? [^:]{1,40}: ")
_ASSIST = re.compile(r"[\s,;(–-]+(?:sur\s+)?(?:passe(?:\s+d[ée]cisive)?|passeuse|assist)\s*(?:de|du|par|:)?\s*(?:n\s?[°ºo]\s?|#)?(\d{1,2})\s*\)?$", re.I)
_SCORE_LINE = re.compile(r"(?:score|r[ée]sultat|final|mi[- ]?temps|fin d[eu]|q[1-4]\b)[^\d]*(?:[1-4]\b[^\d]*)?\d{1,2}\s*[-–à]\s*\d{1,2}", re.I)
_NAME = re.compile(r"[A-ZÀ-ÖØ-Þ][\w'’.-]*(?: [A-ZÀ-ÖØ-Þ][\w'’.-]*){0,2}")
# Mots qui changent le sens de l'action : jamais pris pour un nom de joueuse.
_NOT_A_NAME = re.compile(r"\b(?:annul|refus|non|pas|sans|faux|fausse|presque|manqu|rat[ée]|invalid|contest|hors|erreur|aucun|no|not|avec|sur|apr[èe]s|avant)", re.I)
_PLAYER = re.compile(r"(?:n\s?[°ºo]\s?|#)?(\d{1,2})?\s*[.)\-–:]?\s*([^\d:=]*?)\s*[:=–-]?\s*((?<!\d)\d{1,3}\s+[^\d\s].*)")
_STAT = re.compile(r"\s*(\d{1,3})\s+([^\d,;+/|&()]+?)\s*(?:[,;+/|&]|\bet\b|$|(?=\s\d))", re.I)


@lru_cache(maxsize=2048)
def _known_action(words):
    """L'import lit-il ces mots comme une action, sans refus ?"""
    from analytics.app_bridge import merge_csv_files
    if not re.search(r'[^\W\d_]{2}', words):
        return False
    buf = io.StringIO()
    csv.writer(buf).writerows([['periode', 'chrono', 'equipe', 'joueur', 'type'], ['1', '5:00', 'A', '5', words]])
    try:
        _t, kept, errors, _d = merge_csv_files([('x.csv', buf.getvalue())])
    except ValueError:
        return False
    return len(kept) == 1 and not errors


def _team_out(line, aliases):
    """(ligne sans le nom d'équipe, nom) ; une seule équipe nommée, sinon (ligne, '')."""
    from analytics.team_layout import side
    words = line.split()
    found = []
    for size in (4, 3, 2, 1):
        for i in range(len(words) - size + 1):
            bit = ' '.join(words[i:i + size]).strip(' :,;-–()')
            if len(bit) > 1 and not bit.isdecimal() and not _known_action(bit) and side(bit, aliases):
                found.append((i, size, bit))
        if found:
            break
    if len({side(b, aliases) for _, _, b in found}) != 1:
        return line, ''
    i, size, bit = found[0]
    return ' '.join(words[:i] + words[i + size:]), bit


def _split_name(words):
    """« 5 Ana But » : (action, nom) ; ('', '') si aucune coupure sûre."""
    clean = words.strip(' :,;-–.()')
    if _known_action(clean):
        return clean, ''
    bits = clean.split()
    for k in range(1, len(bits)):
        for action, name in ((' '.join(bits[k:]), ' '.join(bits[:k])), (' '.join(bits[:-k]), ' '.join(bits[-k:]))):
            name, action = name.strip(' :,;-–.()'), action.strip(' :,;-–.()')
            if _NAME.fullmatch(name) and not _NOT_A_NAME.search(name) and not _known_action(name) and _known_action(action):
                return action, name
    return '', ''


def _period_of(match):
    return match.group(1) or match.group(2)


def _journal(lines, aliases):
    rows, period, team, good, started = [], '', '', 0, False
    from analytics.team_layout import side
    for line in lines:
        written = sum(1 for r in rows if r)
        if written >= 25 and 2 * good < written:
            return None  # un texte, pas un journal
        rest = _BULLET.sub('', line).strip()
        if not rest:
            rows.append([])
            continue
        title = rest.strip(' :-–=*')
        m = _PERIOD.fullmatch(title)
        if m:
            period, started = _period_of(m), True
            rows.append([])
            continue
        if side(title, aliases) and len(title) > 1:
            team, started = title, True
            rows.append([])
            continue
        m, own = _PERIOD.search(rest), period
        if m:
            own, rest = _period_of(m), (rest[:m.start()] + ' ' + rest[m.end():])
        clocks = _CLOCK.findall(rest)
        clock = f'{int(clocks[0][0])}:{clocks[0][1]}' if len(clocks) == 1 and int(clocks[0][1]) < 60 else ''
        rest = _CLOCK.sub(' ', rest) if clock else rest
        rest = ' '.join(rest.split())
        given = _ASSIST.search(rest)
        helper = given.group(1) if given and _CAP.search(rest[:given.start()]) else ''  # « But 5 passe 7 » ; « Passe 7 » seule reste une action
        rest, named = _team_out(rest[:given.start()] if helper else rest, aliases)
        caps = _CAP.findall(rest)
        cap = caps[0] if len(caps) == 1 else ''
        action, name = _split_name(' '.join(_CAP.sub(' ', rest).split())) if len(caps) <= 1 else ('', '')
        if action and (cap or name or named or team):
            good, started = good + 1, True
            rows.append([own, clock, named or team, cap, name, action, helper])
        elif not started and not caps and not clocks:
            rows.append([])  # titre au-dessus des notes
        else:
            rows.append([own, clock, named or team, '', '', line.strip(), ''])  # refusée et listée par l'import
    body = [r for r in rows if r]
    if good < 2 or good < 0.6 * len(body):
        return None
    return _table(['Quart', 'Temps', 'Équipe', 'Bonnet', 'Nom', 'Action', 'Passeuse'], rows)


def _stats(text):
    from analytics.box_score import STATS, _column
    out, at = {}, 0
    text = text.strip(' .')
    while at < len(text):
        m = _STAT.match(text, at)
        stat = _column(m.group(2).strip()) if m else None
        if stat not in STATS or stat in out:
            return None
        out[stat], at = m.group(1), m.end()
    return out


def _totals(lines, aliases):
    """Une ligne par joueuse : toutes doivent être comprises (un total amputé d'une joueuse serait faux)."""
    from analytics.box_score import LABELS
    from analytics.team_layout import side
    players, teams, scores, team, started = [], [], [], '', False
    for line in lines:
        rest = _BULLET.sub('', line).strip()
        title = rest.strip(' :-–=*')
        if not title:
            continue
        if side(title, aliases) and len(title) > 1:
            team, started = title, True
            continue
        if _SCORE_LINE.match(title):
            scores.append(title)
            continue
        m = _PLAYER.fullmatch(rest)
        found = _stats(m.group(3)) if m else None
        if not found:
            if started or re.search(r'\d', _DATE.sub('', rest)) or len(players) + len(teams):
                return None
            continue  # titre
        started = True
        cap, name = m.group(1) or '', m.group(2).strip(' :,;-–.()')
        if not cap and side(name, aliases):
            teams.append((name, found))
            continue
        rest_name, named = _team_out(name, aliases) if name else (name, '')
        if not cap and not rest_name or rest_name and not re.fullmatch(r"[^\W\d_][\w'’. -]*", rest_name):
            return None
        players.append((named or team, cap, rest_name, found))
    if len(players) < 2 and not (len(teams) == 2 and not players):
        return None
    if any(t for t, *_ in players) and not all(t for t, *_ in players):
        return None
    if scores and not (players and players[0][0]):
        return None  # sans équipe écrite, une ligne de score ne peut pas être listée à part
    cols = [s for s in LABELS if any(s in f for *_, f in players + teams)]
    if players:
        rows = [[t, c, n] + [f.get(s, '') for s in cols] for t, c, n, f in players]
        rows += [[t, '', 'Total'] + [f.get(s, '') for s in cols] for t, f in teams]
        rows += [[f'{s[:40]} (score non lu)', '', '-'] + [''] * len(cols) for s in scores]  # refusée et listée par l'import
        return _table(['Équipe', 'Bonnet', 'Nom'] + [LABELS[s] for s in cols], rows)
    return _table(['Équipe'] + [LABELS[s] for s in cols], [[t] + [f.get(s, '') for s in cols] for t, f in teams])


_GOAL_WORD = re.compile(r"\b(?:buteu(?:se|r)s?|buts?|marqueu(?:se|r)s?|scorers?|goals?)\b", re.I)
_RESULT = re.compile(r"(.+?)\s+(\d{1,2})\s*[-–:à]\s*(\d{1,2})\s+(.+?)(?:\s*\([\d\s,;/–-]*\))?")
_SCORER = re.compile(r"(?:(?:n\s?[°ºo]\s?|#)?(?P<cap>\d{1,2})\s*[-.]?\s*)?(?P<name>[^\W\d_][^\d(),;:/+×]*?)?\s*(?:\(\s*(?P<n1>\d{1,2})\s*(?:buts?)?\s*\)|(?:[x×]\s?)?(?P<n2>\d{1,2})\s*(?:buts?)?)?", re.I)


def _scorer_items(text):
    """[(bonnet, nom, buts)] de « Ana (3), Lea, 7 Zoé x2 » ; None au moindre doute (« 3 Ana » : bonnet ou buts ?)."""
    from analytics.box_score import STATS, _column
    out = []
    for item in re.split(r"\s*(?:[,;+/&]|\bet\b|\band\b)\s*", text.strip(' .')):
        m = _SCORER.fullmatch(item.strip())
        if not m or not item.strip():
            return None
        name, count = (m.group('name') or '').strip(' -–.'), m.group('n1') or m.group('n2')
        if name and (_NOT_A_NAME.search(name) or _column(name) in STATS or not re.fullmatch(r"[^\W\d_][\w'’. -]*", name) or len(name.split()) > 3 or _known_action(name)):
            return None
        if m.group('cap') and not count or not name and not m.group('cap'):
            return None
        out.append((m.group('cap') or '', name, int(count or 1), not count))
    keys = [(c, n.lower()) for c, n, *_ in out]
    if any(keys.count(k) > 1 and not single for k, (*_, single) in zip(keys, out)):
        return None  # « Ana 3, Ana 2 » : deux joueuses ?
    first = {k: (c, n) for k, (c, n, *_) in reversed(list(zip(keys, out)))}
    return [(*first[k], sum(n for key, (_, _, n, _) in zip(keys, out) if key == k)) for k in dict.fromkeys(keys)]  # « Ana, Ana, Léa » : 2 et 1


def _scorers(lines, aliases):
    """P1-975 : « Granville 4 - 2 Cherbourg » puis « Buteuses Granville : Ana (3), Léa » (compte rendu de match, message) -> une ligne par buteuse. Exigé : le mot
    « but » ou « buteuse », ou un résultat dont les deux scores égalent les sommes. Le résultat écrit devient la ligne « Total » (écart signalé par l'import)."""
    from analytics.team_layout import side
    score, found, said = {}, {}, False
    for line in lines:
        rest = _BULLET.sub('', line).strip()
        if not rest.strip(' :-–=*') or _DATE.fullmatch(rest):
            continue
        m = _RESULT.fullmatch(rest.rstrip(' .'))
        if m and side(m.group(1), aliases) and side(m.group(4), aliases) and side(m.group(1), aliases) != side(m.group(4), aliases):
            if score:
                return None
            score = {side(m.group(1), aliases): int(m.group(2)), side(m.group(4), aliases): int(m.group(3))}
            continue
        head, colon, items = rest.partition(':')
        word = bool(_GOAL_WORD.search(head))
        said = said or word or bool(colon and _GOAL_WORD.search(items))  # « 5 (3 buts) »
        if not colon or not items.strip():
            if re.search(r'\d', head) or not word and found:
                return None
            continue  # « Buteuses », titre
        total = re.search(r'\(?\b(\d{1,2})\)?(?:\s*buts?)?\s*$', head)
        plain = re.sub(r"^(?:de|du|d'|d’|pour)\s*", '', _GOAL_WORD.sub(' ', head[:total.start()] if total else head).strip(' -–('), flags=re.I).strip()
        team = side(plain, aliases) if plain else None
        if team:
            blocks = [(team, items)]
        elif not plain and word and len(score) == 2 and items.count(';') == 1:  # « Buts : Ana 3, Lea ; Zoé 2 », dans l'ordre du résultat
            blocks = list(zip(score, items.split(';')))
        else:
            return None
        for side_, text in blocks:
            players = _scorer_items(text)
            if players is None or side_ in found:
                return None
            found[side_] = players
            if total and score.setdefault(side_, int(total.group(1))) != int(total.group(1)):
                return None
    sums = {T: sum(n for *_, n in players) for T, players in found.items()}
    if not found or not said and (len(found) < 2 or sums != score):
        return None
    rows = [[T, cap, name, str(n)] for T in found for cap, name, n in found[T]]
    rows += [[T, '', 'Total', str(score[T])] for T in found if T in score]
    return _table(['Équipe', 'Bonnet', 'Nom', 'Buts'], rows)


def _table(head, rows):
    used = [j for j in range(len(head)) if any(r and r[j] for r in rows)]
    rows = rows[1:] if rows and not rows[0] else rows  # l'en-tête prend la place du titre : mêmes numéros de ligne
    out = io.StringIO()
    csv.writer(out, delimiter=';', lineterminator='\n').writerows([[head[j] for j in used]] + [[r[j] for j in used] if r else [] for r in rows])
    return out.getvalue()


def convert(text, aliases=None):
    """Tableau CSV, ou None si ce ne sont pas des notes ligne à ligne sûres."""
    from analytics.app_bridge import COLS, _header_map
    from analytics.box_score import is_box_score
    lines = str(text or '').lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n').split('\n')
    if sum(bool(_CHAT.match(ln)) for ln in lines) >= 2:
        lines = [_CHAT.sub('', ln) for ln in lines]
        text = '\n'.join(lines)
    while lines and not lines[-1].strip():
        lines.pop()
    full = [ln for ln in lines if ln.strip()]
    if 1 <= len(full) <= 40 and not any('\t' in ln or len(ln) > 400 for ln in full):
        found = _scorers(full, aliases)
        if found:
            return found
    if not 2 <= len(full) <= 600 or any('\t' in ln or ';' in ln or len(ln) > 160 for ln in full) or is_box_score(text):
        return None
    if any(len(set(_header_map([c for c in ln.split(',') if c.strip()]).values()) & set(COLS)) >= 2 for ln in full[:12] if ',' in ln):
        return None  # un vrai tableau à virgules
    cells = [re.split(r'\s{2,}', ln.strip()) for ln in full]
    if len(cells[0]) >= 3 and all(len(c) == len(cells[0]) for c in cells):  # tableau aligné avec des espaces
        return _table(cells[0], [c for ln in lines[lines.index(full[0]) + 1:] for c in [re.split(r'\s{2,}', ln.strip()) if ln.strip() else []]])
    return _totals(lines, aliases) or _journal(lines, aliases)
