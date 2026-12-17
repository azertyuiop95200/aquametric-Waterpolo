"""Motifs partagés des bandeaux de diffusion (ralenti, pause, fin de match).

P1-535 : une seule définition pour la lecture OCR (`scoreboard_ocr`) et le moteur de score (`autonomous_engine`).
Le texte doit être en majuscules, accents retirés (É/È → E), espaces normalisés.
"""
from __future__ import annotations

import re

REPLAY_RE = re.compile(r"\b(?:REPLAY|RALENTI|SLOW\s*MOTION|SLOWMO)\b")
FINAL_RE = re.compile(r"\b(?:FINAL|FULL\s*TIME|FIN\s+DU\s+MATCH|MATCH\s+TERMINE|FT)\b")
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
# P1-558 (b) : « END Q1 » (sans « OF ») et « FIN DU 2E QT » n'étaient pas des écrans de pause.
BREAK_RE = re.compile(
    r"\b(?:BREAK|PAUSE|INTERVAL|HALF\s*TIME|HALFTIME|MI[\s-]*TEMPS|QUARTER\s+BREAK"
    r"|END\s+(?:OF\s+)?(?:THE\s+)?(?:[1-4]\s*(?:ST|ND|RD|TH)\s+)?(?:QUARTER|PERIOD|Q)"
    r"|FIN\s+D[UE]\s+(?:LA\s+)?(?:[1-4]\s*(?:ER|RE|ERE|E|EME)\s+)?(?:QUART|QTR|QT|PERIODE|Q\s*[1-4]|P\s*[1-4])"
    r"|(?:RE)?STARTS?\s+IN|BEGINS?\s+IN|WARM\s*-?\s*UP|PRE\s*-?\s*(?:MATCH|GAME)|ECHAUFFEMENT"
    r"|(?:REPRISE|DEBUT|COUP\s+D\W?ENVOI)\s+DANS|" + _NEXT_PERIOD + r")(?![A-Z])"
)


def fold(text: str | None) -> str:
    upper = (text or "").upper().replace("É", "E").replace("È", "E").replace("Ê", "E").replace("À", "A")
    return " ".join(upper.split())
