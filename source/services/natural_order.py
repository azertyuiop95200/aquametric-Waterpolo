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

# P2-336 : fichiers découpés automatiquement par les caméras GoPro (limite ~4 Go, soit quelques minutes en 4K : un match
# filmé d'une traite donne plusieurs « chapitres »). Le numéro de CHAPITRE précède le numéro d'ENREGISTREMENT dans le
# nom : GX010042, GX020042 (enregistrement 42, chapitres 1 et 2), GX010043… ; ancien schéma GOPR0042 (chapitre 1),
# GP010042 (chapitre 2), GP020042 (chapitre 3). L'ordre numérique plaçait tous les premiers chapitres avant les
# seconds (GX010042, GX010043, GX020042) : parties assemblées dans le désordre, périodes et instants faux.
_GOPRO_FIRST = re.compile(r"^gopr(\d{4})$")
_GOPRO_CHAPTER = re.compile(r"^(gp|gh|gx|gs|gl)(\d{2})(\d{4})$")


def _gopro_key(text: str) -> list | None:
    """Clé (enregistrement, chapitre) d'un nom de fichier GoPro, ou None. Nom exact seulement (pas de suffixe)."""
    path = Path(text)
    stem, ext = path.stem, path.suffix
    first = _GOPRO_FIRST.match(stem)
    if first:
        return [["gopro ", int(first.group(1)), " ", 1, ""], ext]
    chapter = _GOPRO_CHAPTER.match(stem)
    if not chapter:
        return None
    prefix, number, record = chapter.group(1), int(chapter.group(2)), int(chapter.group(3))
    # ancien schéma : GOPR = chapitre 1, GP01 = chapitre 2 ; nouveau (GH/GX/GS/GL) : GX01 = chapitre 1
    return [["gopro ", record, " ", number + 1 if prefix == "gp" else number, ""], ext]


def _fold(text: str) -> str:
    """Minuscules sans accents (« Deuxième » -> « deuxieme »)."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def natural_key(name: str) -> list:
    """Clé de tri : chiffres comparés comme des nombres, lettres sans casse ni accents, ordinaux en toutes lettres
    lus comme leur numéro (mot entier seulement), sur le nom seul (pas le dossier).

    P1-400 : le nom SANS extension est comparé d'abord, l'extension ensuite. Comparer le nom complet plaçait
    « match (1).mp4 » avant « match.mp4 » (« ( » / espace < « . ») : les copies numérotées par le navigateur ou le
    téléphone (« match.mp4 », « match (1).mp4 », « match (2).mp4 ») et les suites (« Q1.mp4 », « Q1-suite.mp4 »)
    étaient assemblées avec la première partie en DERNIER — périodes et instants faux.

    ``re.split`` avec groupe capturant alterne toujours texte / nombre : les clés restent comparables entre elles
    (clé = [parties du nom, extension])."""
    text = _fold(Path(str(name or "")).name)
    gopro = _gopro_key(text)
    if gopro is not None:
        return gopro
    path = Path(text)
    stem, ext = (path.stem, path.suffix) if text else ("", "")
    stem = _WORD.sub(lambda m: str(_ORDINAL_WORDS[m.group(0)]) if m.group(0) in _ORDINAL_WORDS else m.group(0), stem)
    parts = _DIGITS.split(stem)
    return [[int(t) if i % 2 else t for i, t in enumerate(parts)], ext]
