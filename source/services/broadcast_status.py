"""Motifs partagés des bandeaux de diffusion (ralenti, pause, fin de match).

P1-535 : une seule définition pour la lecture OCR (`scoreboard_ocr`) et le moteur de score (`autonomous_engine`).
Le texte doit être en majuscules, accents retirés (É/È → E), espaces normalisés.
"""
from __future__ import annotations

import re

REPLAY_RE = re.compile(r"\b(?:REPLAY|RALENTI|SLOW\s*MOTION|SLOWMO)\b")
FINAL_RE = re.compile(r"\b(?:FINAL|FULL\s*TIME|FIN\s+DU\s+MATCH|MATCH\s+TERMINE|FT)\b")
# P1-561 : nom de la PHASE de compétition affiché en permanence sur le bandeau d'un match à élimination (« SEMI-FINAL »,
# « QUARTER FINAL », « 1/4 FINAL », « 1/2 FINALE », « GRAND FINAL », « FINAL FOUR », « EURO 2026 FINAL Q2 5:31 ») : lu
# comme « fin de match » sur CHAQUE image → toutes les lectures bloquées (ralenti/pause/fin), relecture dense arrêtée et
# 3 buts sur 4 perdus (sonde : 4 → 1). La phase n'est jamais un statut ; « FINAL » seul n'est un statut de fin que sans
# chrono de période en cours (« FINAL CNM 9-7 GWP », « Q4 0:00 FINAL » restent des fins de match).
COMPETITION_STAGE_RE = re.compile(
    r"(?<![A-Z0-9])(?:(?:SEMI|QUARTER|EIGHTH|GRAND|SUPER|PLAY\s*-?\s*OFFS?"
    r"|1\s*/\s*(?:2|4|8|16)\s*(?:EME|E|TH|ST|ND)?(?:\s+DE)?)\s*-?\s*FINAL(?:E|ES|S)?"
    r"|FINAL\s*-?\s*(?:FOUR|EIGHT|SIX|4|6|8)(?![\d:.])|(?:PETITE|GRANDE)\s+FINALE)(?![A-Z])"
)
_STRICT_FINAL_RE = re.compile(r"\b(?:FULL\s*TIME|FIN\s+DU\s+MATCH|MATCH\s+TERMINE|FT|FINAL\s+SCORE)\b")
_LIVE_PERIOD_RE = re.compile(r"(?<![A-Z0-9])(?:Q|P|PER)\s*[1-4](?![A-Z0-9])|(?<![A-Z0-9])[1-4]\s*(?:ST|ND|RD|TH)(?![A-Z])")
_LIVE_CLOCK_RE = re.compile(r"(?<![\d:.])([0-9])\s*[:.]\s*([0-5]\d)(?![\d:.])")


# P1-566 : libellé EXPLICITE de séance de tirs au but (« PSO 0:00 », « SHOOT-OUT », « PENALTY SHOOTOUT », « TIRS AU BUT »,
# « SÉANCE DE TIRS », « SO 0:00 »). Une vidéo (ou une partie, ou un extrait YouTube) qui commence à la séance n'a aucune
# ligne de Q4 avant : chaque tir au but réussi devenait un but du match (sonde : 6 buts fabriqués). « SO » seul n'est
# retenu que juste devant un chrono ; « PENALTY » / « PEN » seuls (penalty de 5 m pendant le jeu) ne le sont jamais.
SHOOTOUT_RE = re.compile(
    r"(?<![A-Z0-9])(?:PSO|SHOOT\s*-?\s*OUTS?|TIRS?\s+AU\s+BUT|SEANCE\s+DE\s+TIRS"
    r"|SO\s*[1-9]?(?=\s+\d{1,2}\s*[:.]\s*\d{2}(?!\d)))(?![A-Z])"
)


def is_shootout_status(text: str | None) -> bool:
    return bool(SHOOTOUT_RE.search(fold(text)))


def is_final_status(text: str | None) -> bool:
    """Statut « fin de match » (P1-561) : phase de compétition retirée, « FINAL » seul ignoré si chrono en cours."""
    folded = COMPETITION_STAGE_RE.sub(" ", fold(text))
    if not FINAL_RE.search(folded):
        return False
    if _STRICT_FINAL_RE.search(folded):
        return True
    running = any(int(m.group(1)) * 60 + int(m.group(2)) > 0 for m in _LIVE_CLOCK_RE.finditer(folded))
    return not (running and _LIVE_PERIOD_RE.search(folded))
# P1-559 : annonce de la période suivante (« NEXT: Q2 1:30 », « UP NEXT 3RD QUARTER », « COMING UP: Q3 2:00 »,
# « À SUIVRE : 2E PÉRIODE », « PROCHAIN QT 2 ») : la période annoncée commençait pendant la pause (frise des périodes) et
# le compte à rebours était lu comme son chrono. « NEXT » seul reste ignoré (ambigu) : il faut un libellé de période juste
# après (deux mots au plus, « : » ou « - » tolérés).
_PERIOD_TOKEN = (
    r"(?:Q\s*[1-4]|[1-4]\s*(?:ST|ND|RD|TH|EME|ERE|ER|E)?\s+(?:QUARTER|PERIOD|PERIODE|QUART|QTR|QT)"
    r"|(?:QUARTER|PERIOD|PERIODE|QUART|QTR|QT)(?:\s*[1-4])?|OVERTIME|OT\s*[1-9]?|HALF|MI\s*-?\s*TEMPS)"
)
_NEXT_PERIOD = (
    r"(?:(?:UP\s+)?NEXT|COMING\s+UP|A\s+SUIVRE|PROCHAIN(?:E)?)\s*[:\-–]?\s*(?:(?:THE|LA|LE)\s+)?" + _PERIOD_TOKEN
)
# P1-558 : écrans d'attente avant une reprise (« 2ND QUARTER STARTS IN 1:30 », « WARM UP 4:00 », « PRE-MATCH 10:00 »,
# « REPRISE DANS 1:30 ») : le compte à rebours n'est jamais le chrono de la période annoncée.
UPCOMING_RE = re.compile(
    r"\b(?:(?:RE)?STARTS?\s+IN|BEGINS?\s+IN|WARM\s*-?\s*UP|PRE\s*-?\s*(?:MATCH|GAME)|ECHAUFFEMENT"
    r"|(?:REPRISE|DEBUT|COUP\s+D\W?ENVOI)\s+DANS|" + _NEXT_PERIOD + r")(?![A-Z])"
)
# P1-570 : « 1ÈRE MI-TEMPS » / « 2E MI-TEMPS 3:12 » = PÉRIODE d'un match en mi-temps (comme « 2ND HALF »), pas la pause :
# chaque lecture en jeu d'une diffusion française était prise pour un écran de pause (score et chrono jamais utilisés,
# aucun but). « LERE » / « IERE » : « 1 » mal lu par l'OCR. « MI-TEMPS » seul reste la pause. Gabarit placé devant chaque « MI-TEMPS » de BREAK_RE.
_NOT_AFTER_HALF_ORDINAL = "".join(
    rf"(?<!{o} )(?<!{o})" if o[-1].isalpha() and o[0].isdigit() else rf"(?<!{o} )"
    for o in ("1ERE", "1RE", "1ER", "2E", "2EME", "2ND", "2NDE", "1ST", "PREMIERE", "SECONDE", "DEUXIEME", "SECOND",
              "FIRST", "LERE", "IERE", "LRE", "IRE")
)
# P1-558 (b) : « END Q1 » (sans « OF ») et « FIN DU 2E QT » n'étaient pas des écrans de pause.
BREAK_RE = re.compile(
    r"\b(?:BREAK|PAUSE|INTERVAL|HALF\s*TIME|HALFTIME|" + _NOT_AFTER_HALF_ORDINAL + r"MI[\s-]*TEMPS|QUARTER\s+BREAK"
    r"|END\s+(?:OF\s+)?(?:THE\s+)?(?:[1-4]\s*(?:ST|ND|RD|TH)\s+)?(?:QUARTER|PERIOD|Q)"
    r"|FIN\s+D[UE]\s+(?:LA\s+)?(?:[1-4]\s*(?:ER|RE|ERE|E|EME)\s+)?(?:QUART|QTR|QT|PERIODE|Q\s*[1-4]|P\s*[1-4])"
    r"|(?:RE)?STARTS?\s+IN|BEGINS?\s+IN|WARM\s*-?\s*UP|PRE\s*-?\s*(?:MATCH|GAME)|ECHAUFFEMENT"
    r"|(?:REPRISE|DEBUT|COUP\s+D\W?ENVOI)\s+DANS|" + _NEXT_PERIOD + r")(?![A-Z])"
    # P1-560 : écran de pause plus large que la zone apprise : le statut est COUPÉ en fin de lecture (« CNM 1-1 GWP
    # QUARTER BRI », « HALF TI », « END OF QUA », « FIN DU 1ER QU », « END OF », « FIN DU », « MI-TEM »). Le score de l'écran de pause n'était
    # jamais lu (relecture dense arrêtée, buts fondus dans de larges fenêtres). Seulement en FIN de texte (rien d'autre
    # que de la ponctuation après) et seulement après un libellé de période complet ; un mot coupé ambigu (« QUARTER I »
    # = « QUARTER 1 » mal lu, « QUARTER T ») n'est jamais un statut.
    r"|\b(?:(?:QUARTER|QTR|PERIODE|PERIOD|HALF)\s*(?:B(?:R[A-Z]{0,3})?|TI[A-Z]{0,2}|IN[A-Z]{1,4}|PA[A-Z]{0,2})"
    r"|END\s+OF(?:\s+THE)?|END\s+(?:OF\s+)?(?:THE\s+)?(?:[1-4]\s*(?:ST|ND|RD|TH)\s+)?(?:QU[A-Z]{0,5}|PER[A-Z]{0,3})"
    r"|FIN\s+D[UE](?:\s+LA)?|FIN\s+D[UE]\s+(?:LA\s+)?(?:[1-4]\s*(?:ER|RE|ERE|E|EME)\s+)?(?:QU[A-Z]{0,3}|PER[A-Z]{0,4})"
    r"|" + _NOT_AFTER_HALF_ORDINAL + r"MI[\s-]*TE[MPS]{0,3})(?=[^A-Z0-9]*$)"
)


def fold(text: str | None) -> str:
    upper = (text or "").upper().replace("É", "E").replace("È", "E").replace("Ê", "E").replace("À", "A")
    return " ".join(upper.split())
