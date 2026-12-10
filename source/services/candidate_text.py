"""Textes des candidats automatiques en français (P2-222).

La détection audio écrivait « Referee-whistle-like audio burst near 3000 Hz. » : texte anglais affiché tel quel dans
le rapport, les extraits et l'export. Les nouvelles analyses écrivent le texte français ; les candidats déjà
enregistrés sont traduits à l'affichage (même sens : un son ressemblant à un sifflet, jamais un sifflet confirmé)."""
from __future__ import annotations

import re

_WHISTLE = re.compile(r"Referee-whistle-like audio burst near (\d+(?:\.\d+)?) Hz\.?")


def whistle_summary(peak_hz: float) -> str:
    return f"Son ressemblant à un coup de sifflet d'arbitre (pic vers {peak_hz:.0f} Hz) — à vérifier."


def fr_summary(text):
    if not isinstance(text, str) or "Referee-whistle-like" not in text:
        return text
    return _WHISTLE.sub(lambda m: whistle_summary(float(m.group(1))), text)
