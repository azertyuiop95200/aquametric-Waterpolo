"""Motifs partagés des bandeaux de diffusion (ralenti, pause, fin de match).

P1-535 : une seule définition pour la lecture OCR (`scoreboard_ocr`) et le moteur de score (`autonomous_engine`).
Le texte doit être en majuscules, accents retirés (É/È → E), espaces normalisés.
"""
from __future__ import annotations

import re

REPLAY_RE = re.compile(r"\b(?:REPLAY|RALENTI|SLOW\s*MOTION|SLOWMO)\b")
FINAL_RE = re.compile(r"\b(?:FINAL|FULL\s*TIME|FIN\s+DU\s+MATCH|MATCH\s+TERMINE|FT)\b")
BREAK_RE = re.compile(
    r"\b(?:BREAK|PAUSE|INTERVAL|HALF\s*TIME|HALFTIME|MI[\s-]*TEMPS|QUARTER\s+BREAK"
    r"|END\s+OF\s+(?:THE\s+)?(?:[1-4]\s*(?:ST|ND|RD|TH)\s+)?(?:QUARTER|PERIOD|Q)"
    r"|FIN\s+D[UE]\s+(?:LA\s+)?(?:[1-4]\s*(?:ER|RE|ERE|E|EME)\s+)?(?:QUART|PERIODE|Q\s*[1-4]|P\s*[1-4]))(?![A-Z])"
)


def fold(text: str | None) -> str:
    upper = (text or "").upper().replace("É", "E").replace("È", "E").replace("Ê", "E")
    return " ".join(upper.split())
