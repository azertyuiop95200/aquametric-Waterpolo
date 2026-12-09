"""Ordre naturel des noms de fichiers (Q1, Q2 … Q10), commun à tous les imports de plusieurs parties vidéo.

L'ordre lexical place « Q10 » avant « Q2 » : sur un match découpé en 10 parties ou plus, les parties (donc les périodes
et les instants) étaient assemblées dans le mauvais ordre."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

_DIGITS = re.compile(r"(\d+)")

# P1-307 : ordinaux écrits en toutes lettres (« Première période », « Deuxième période », « first half »,
# « second half ») : l'ordre alphabétique plaçait « Deuxième » avant « Première » et « fourth » avant « second » —
# parties assemblées dans le désordre, périodes et instants faux. Remplacés par leur numéro dans la clé de tri.
_ORDINAL_WORDS = {
    "premier": 1, "premiere": 1, "first": 1,
    "deuxieme": 2, "second": 2, "seconde": 2,
    "troisieme": 3, "third": 3,
    "quatrieme": 4, "fourth": 4,
    "cinquieme": 5, "fifth": 5,
    "sixieme": 6, "sixth": 6,
    "septieme": 7, "seventh": 7,
    "huitieme": 8, "eighth": 8,
    "neuvieme": 9, "ninth": 9,
    "dixieme": 10, "tenth": 10,
}
_WORD = re.compile(r"[a-z]+")


def _fold(text: str) -> str:
    """Minuscules sans accents (« Deuxième » -> « deuxieme »)."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def natural_key(name: str) -> list:
    """Clé de tri : chiffres comparés comme des nombres, lettres sans casse ni accents, ordinaux en toutes lettres
    lus comme leur numéro (mot entier seulement), sur le nom seul (pas le dossier).

    ``re.split`` avec groupe capturant alterne toujours texte / nombre : les clés restent comparables entre elles."""
    text = _fold(Path(str(name or "")).name)
    text = _WORD.sub(lambda m: str(_ORDINAL_WORDS[m.group(0)]) if m.group(0) in _ORDINAL_WORDS else m.group(0), text)
    parts = _DIGITS.split(text)
    return [int(t) if i % 2 else t for i, t in enumerate(parts)]
