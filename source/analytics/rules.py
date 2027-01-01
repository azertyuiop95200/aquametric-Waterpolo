"""P1-888 : règles de durée et de terrain en vigueur à la date du match.

Sources : World Aquatics, Water Polo Rules, version du 25 juin 2025 (WP 1.2 terrain de 25 m hommes et femmes, WP 8.12
possession 28 s puis 18 s, WP 9.3 exclusion 18 s) ; FFN, Réglementation water-polo 2025-2026 (art. 1.2, 4.1.1, 9.3).
Inchangé en 2026-2027 (vérifié le 21/12/2026 : World Aquatics, Competition Regulations du 18/02/2026, art. 9, 10.5.2, 10.8,
20.2.2 ; FFN, Règlement sportif 2026-2027, art. 8.3.3, 21.1) : la phrase du rapport ne nomme donc plus une seule saison.
Avant : possession 30 s puis 20 s, exclusion 20 s, 30 m (hommes) / 25 m (femmes).
"""
import re
from dataclasses import asdict, dataclass
from datetime import date


@dataclass(frozen=True)
class Rules:
    exclusion_s: int
    possession_s: int
    second_possession_s: int
    men_length_m: float
    women_length_m: float = 25.0
    label: str = ''

    def as_dict(self):
        return asdict(self)

    def pool_length(self, category):
        return self.men_length_m if category == 'hommes' else self.women_length_m


RULES_2025 = Rules(18, 28, 18, 25.0, label='règles en vigueur depuis juillet 2025')
RULES_BEFORE_2025 = Rules(20, 30, 20, 30.0, label="règles d'avant juillet 2025")
# Entrée en vigueur le 25 juin 2025 (World Aquatics) et au début de la saison 2025-2026 (FFN).
CHANGE_DATE = date(2025, 7, 1)


# P3-2483 : mois écrit en lettres (« 12 octobre 2024 », « samedi 12 oct. 2024 », « 1er mars 2025 », « October 12, 2024 »,
# « 12 October 2024 ») : fréquent dans les lignes de titre des feuilles exportées ; avant, jamais lu.
_MONTHS = {'janv': 1, 'jan': 1, 'janvier': 1, 'january': 1, 'fevr': 2, 'fev': 2, 'fevrier': 2, 'feb': 2, 'february': 2,
           'mars': 3, 'mar': 3, 'march': 3, 'avr': 4, 'avril': 4, 'apr': 4, 'april': 4, 'mai': 5, 'may': 5, 'juin': 6,
           'jun': 6, 'june': 6, 'juil': 7, 'juillet': 7, 'jul': 7, 'july': 7, 'aout': 8, 'aug': 8, 'august': 8,
           'sept': 9, 'sep': 9, 'septembre': 9, 'september': 9, 'oct': 10, 'octobre': 10, 'october': 10, 'nov': 11,
           'novembre': 11, 'november': 11, 'dec': 12, 'decembre': 12, 'december': 12}
_DAYS = r'(?:(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\.?,?\s+)?'
_NAMED_DMY = re.compile(_DAYS + r'(\d{1,2})(?:er|st|nd|rd|th)?\s+([a-zéû]+)\.?\s+(\d{4})(?!\d)', re.I)
_NAMED_MDY = re.compile(_DAYS + r'([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?!\d)', re.I)


def _named_month_date(text):
    import unicodedata
    plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    m = _NAMED_DMY.match(plain)
    if m and m.group(2) in _MONTHS:
        return int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1))
    m = _NAMED_MDY.match(plain)
    if m and m.group(1) in _MONTHS:
        return int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2))
    return None


def parse_match_date(value):
    """Date d'un match (« 2025-10-04 », « 04/10/2025 », « 4.10.25 ») ou None si absente, incomplète ou impossible."""
    text = str(value or '').strip()
    m = re.match(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)', text)
    named = _named_month_date(text)
    if named:
        y, mo, d = named
    elif m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r'(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)', text)
        if not m:
            return None
        d, mo, y = map(int, m.groups())
        y += 2000 if y < 100 else 0
    try:
        return date(y, mo, d)
    except ValueError:
        return None


# P3-2471 : date ÉCRITE dans un fichier importé — ligne de titre étiquetée (« Date : 12/10/2024 », « Date du match;…»,
# « Match date, … ») dans les 10 premières lignes, ou clé « date » / « match_date » d'un JSON (racine ou objet « match »).
# Jamais appliquée seule (ce peut être la date de l'export) : seulement dite quand le match n'a pas de date.
_LABELLED_DATE = re.compile(r'^\W*(?:date(?:\s+du\s+match)?|match\s+date|date\s+of\s+(?:the\s+)?match)(?:\s*[:;,\t=]){1,2}\s*"?\s*([0-9][0-9./-]{5,9}|[^\s",;\t][^",;\t]{5,40})',
                            re.I)


def file_match_date(raw):
    """Date d'un match écrite dans un fichier texte importé (octets ou texte), ou None."""
    if isinstance(raw, (bytes, bytearray)):
        head = bytes(raw[:20000])
        if head[:2] in (b'PK', b'\xd0\xcf') or b'\x00' in head[:4096]:
            return None  # classeur (binaire) : non lu ici
        text = head.decode('utf-8-sig', errors='replace')
    else:
        text = str(raw or '')[:20000]
    stripped = text.lstrip()
    if stripped.startswith('{'):
        import json
        try:
            doc = json.loads(text if isinstance(raw, str) else bytes(raw).decode('utf-8-sig', errors='replace'))
        except (ValueError, TypeError):
            return None
        for obj in (doc.get('match') if isinstance(doc.get('match'), dict) else None, doc):
            for key in ('date', 'match_date', 'date_match', 'matchDate'):
                if isinstance(obj, dict) and isinstance(obj.get(key), str):
                    day = parse_match_date(obj[key])
                    if day:
                        return day
        return None
    for line in text.splitlines()[:10]:
        m = _LABELLED_DATE.match(line)
        day = parse_match_date(m.group(1)) if m else None
        if day:  # P3-2483 : une ligne d'en-tête « date,periode,… » ne clôt plus la recherche
            return day
    return None


def rules_for(match_date=None):
    """Règles du match. Date inconnue : règles actuelles (supposition que le rapport écrit)."""
    day = parse_match_date(match_date)
    return RULES_BEFORE_2025 if day is not None and day < CHANGE_DATE else RULES_2025


def rules_note(match_date=None):
    """Phrase du rapport : règles appliquées et raison."""
    r = rules_for(match_date)
    why = '' if parse_match_date(match_date) else (
        " — date du match absente ou illisible : règles actuelles supposées, la renseigner si le match est antérieur à juillet 2025")
    return f"Durées de jeu : exclusion {r.exclusion_s} s, possession {r.possession_s} s ({r.label}){why}."


def exclusion_s(S):
    """Durée d'exclusion des statistiques ``S`` (``events.compute``) ; sans la clé : anciennes règles."""
    return ((S or {}).get('regles') or {}).get('exclusion_s', RULES_BEFORE_2025.exclusion_s)


def possession_s(S):
    return ((S or {}).get('regles') or {}).get('possession_s', RULES_BEFORE_2025.possession_s)
