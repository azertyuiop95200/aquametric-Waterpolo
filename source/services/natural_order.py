"""Ordre naturel des noms de fichiers (Q1, Q2 … Q10), commun à tous les imports de plusieurs parties vidéo.

L'ordre lexical place « Q10 » avant « Q2 » : sur un match découpé en 10 parties ou plus, les parties (donc les périodes
et les instants) étaient assemblées dans le mauvais ordre."""
from __future__ import annotations

import re
from pathlib import Path

_DIGITS = re.compile(r"(\d+)")


def natural_key(name: str) -> list:
    """Clé de tri : chiffres comparés comme des nombres, lettres sans casse, sur le nom seul (pas le dossier).

    ``re.split`` avec groupe capturant alterne toujours texte / nombre : les clés restent comparables entre elles."""
    parts = _DIGITS.split(Path(str(name or "")).name)
    return [int(t) if i % 2 else t.lower() for i, t in enumerate(parts)]
