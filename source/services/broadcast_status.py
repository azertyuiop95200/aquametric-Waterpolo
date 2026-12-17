"""Motifs partagés des bandeaux de diffusion (ralenti, pause, fin de match).

P1-535 : une seule définition pour la lecture OCR (`scoreboard_ocr`) et le moteur de score (`autonomous_engine`).
Le texte doit être en majuscules, accents retirés (É/È → E), espaces normalisés.
"""
from __future__ import annotations

import re

REPLAY_RE = re.compile(r"\b(?:REPLAY|RALENTI|SLOW\s*MOTION|SLOWMO)\b")
FINAL_RE = re.compile(r"\b(?:FINAL|FULL\s*TIME|FIN\s+DU\s+MATCH|MATCH\s+TERMINE|FT)\b")
# P1-558 : écrans d'attente avant une reprise (« 2ND QUARTER STARTS IN 1:30 », « WARM UP 4:00 », « PRE-MATCH 10:00 »,
# « REPRISE DANS 1:30 ») : le compte à rebours n'est jamais le chrono de la période annoncée.
UPCOMING_RE = re.compile(
    r"\b(?:(?:RE)?STARTS?\s+IN|BEGINS?\s+IN|WARM\s*-?\s*UP|PRE\s*-?\s*(?:MATCH|GAME)|ECHAUFFEMENT"
    r"|(?:REPRISE|DEBUT|COUP\s+D\W?ENVOI)\s+DANS)(?![A-Z])"
)
# P1-558 (b) : « END Q1 » (sans « OF ») et « FIN DU 2E QT » n'étaient pas des écrans de pause.
BREAK_RE = re.compile(
    r"\b(?:BREAK|PAUSE|INTERVAL|HALF\s*TIME|HALFTIME|MI[\s-]*TEMPS|QUARTER\s+BREAK"
    r"|END\s+(?:OF\s+)?(?:THE\s+)?(?:[1-4]\s*(?:ST|ND|RD|TH)\s+)?(?:QUARTER|PERIOD|Q)"
    r"|FIN\s+D[UE]\s+(?:LA\s+)?(?:[1-4]\s*(?:ER|RE|ERE|E|EME)\s+)?(?:QUART|QTR|QT|PERIODE|Q\s*[1-4]|P\s*[1-4])"
    r"|(?:RE)?STARTS?\s+IN|BEGINS?\s+IN|WARM\s*-?\s*UP|PRE\s*-?\s*(?:MATCH|GAME)|ECHAUFFEMENT"
    r"|(?:REPRISE|DEBUT|COUP\s+D\W?ENVOI)\s+DANS)(?![A-Z])"
)


def fold(text: str | None) -> str:
    upper = (text or "").upper().replace("É", "E").replace("È", "E").replace("Ê", "E")
    return " ".join(upper.split())
