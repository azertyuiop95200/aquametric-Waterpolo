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
# P2-440 : mêmes rangs dans les autres langues de water-polo (« Primo tempo », « Secondo tempo », « Erstes / Zweites
# Viertel », « Eerste / Tweede kwart », « Első / Második negyed », « Prva / Druga četvrtina », « Pierwsza / Druga kwarta »,
# « Birinci / İkinci çeyrek », « Первая / Вторая четверть », « Πρώτη / Δεύτερη περίοδος ») : l'ordre alphabétique
# assemblait « Primo, Quarto, Secondo, Terzo » ou « Drittes, Erstes, Viertes, Zweites ». Mots comparés translittérés
# (``fold_ascii``). « cuarto » / « quarto » (quart OU quatrième) = 4 : « Primer cuarto » (1 4) … « Cuarto cuarto » (4 4)
# et « Cuarto 1 » … « Cuarto 4 » (4 1 … 4 4) restent dans le bon ordre.
_ORDINAL_WORDS.update({
    # italien, espagnol, portugais
    "primo": 1, "prima": 1, "secondo": 2, "terzo": 3, "terza": 3, "quarto": 4, "quarta": 4,
    "primer": 1, "primero": 1, "primera": 1, "segundo": 2, "segunda": 2, "tercer": 3, "tercero": 3, "tercera": 3,
    "cuarto": 4, "cuarta": 4, "primeiro": 1, "primeira": 1, "terceiro": 3, "terceira": 3,
    # allemand, néerlandais
    "erste": 1, "erstes": 1, "erster": 1, "ersten": 1, "zweite": 2, "zweites": 2, "zweiter": 2, "zweiten": 2,
    "dritte": 3, "drittes": 3, "dritter": 3, "dritten": 3, "vierte": 4, "viertes": 4, "vierter": 4, "vierten": 4,
    "eerste": 1, "tweede": 2, "derde": 3, "vierde": 4,
    # hongrois, croate / serbe, polonais, tchèque / slovaque, turc
    "elso": 1, "masodik": 2, "harmadik": 3, "negyedik": 4,
    "prva": 1, "prvi": 1, "druga": 2, "drugi": 2, "treca": 3, "treci": 3, "cetvrta": 4, "cetvrti": 4,
    "pierwsza": 1, "pierwszy": 1, "trzecia": 3, "trzeci": 3, "czwarta": 4, "czwarty": 4,
    "prvni": 1, "druha": 2, "druhy": 2, "treti": 3, "ctvrta": 4, "ctvrty": 4,
    "birinci": 1, "ikinci": 2, "ucuncu": 3, "dorduncu": 4,
    # russe, grec (translittérés)
    "pervaja": 1, "pervyj": 1, "vtoraja": 2, "vtoroj": 2, "tretja": 3, "tretij": 3, "cetvertaja": 4, "cetvertyj": 4,
    "proti": 1, "proto": 1, "defteri": 2, "deftero": 2, "deyteri": 2, "deytero": 2, "triti": 3, "trito": 3,
    "tetarti": 4, "tetarto": 4,
})
_WORD = re.compile(r"[^\W\d_]+")

# P2-437 : heures sur 12 h dans le nom (« WhatsApp Video 2026-12-14 at 1.10.44 PM », « Screen Recording … at 12.50.03
# PM », téléphones et Mac en anglais) : l'ordre naturel plaçait « 1.10 PM » avant « 11.55 AM » et « 12.50 PM » — un match
# filmé autour de midi assemblé avec la DERNIÈRE partie en premier. Heure ramenée sur 24 h dans la clé.
_TWELVE_HOUR = re.compile(r"(?<![\d.:])(\d{1,2})([.:_h-])(\d{2})((?:\2\d{2})?)\s*([ap])\.?m\.?(?![a-z])")


# P2-438 : prolongation et tirs au but nommés en toutes lettres à côté de « Q1 … Q4 » / « Quart 1 … 4 » / « Quarter 1 … 4 » :
# « Prolongation », « Overtime », « Penalties » passaient AVANT (« o » / « p » < « q ») — assemblés en tête du match. Rangés
# après tout autre mot (caractère « \uffff »), prolongation avant tirs au but.
# P2-440 : mêmes mots dans les autres langues (« Verlängerung », « Prórroga », « Tempi supplementari », « Dogrywka »,
# « Uzatma », « Rigori », « Fünfmeterwerfen »…), lettres accentuées déjà retirées par ``_fold``.
_OVERTIME = re.compile(r"(?<![a-z])(?:prolongations?|overtime|extra[ -]?time|verlangerung(?:en)?|hosszabbitas|"
                       r"produzet(?:ak|ci)|produzeci|verlenging(?:en)?|prorrogas?|prorrogacao|prolongamento|"
                       r"(?:tempi )?supplementari|tempo supplementare|dogrywka|uzatma|prodlouzeni|prelungiri?)(?![a-z])")
_SHOOTOUT = re.compile(r"(?<![a-z])(?:seance de tirs au but|tirs? au but|penalt(?:ies|ys)|shoot[ -]?outs?|rigori|"
                       r"penaltis|funfmeter(?:werfen|schiessen)|strafworpen|otmeteres(?:ek|parbaj)|peterci|"
                       r"rzuty karne)(?![a-z])")


def _ordinal_word(match: re.Match) -> str:
    from analytics.translit import fold_ascii

    word = match.group(0)
    rank = _ORDINAL_WORDS.get(word) or _ORDINAL_WORDS.get(fold_ascii(word))
    return str(rank) if rank else word


def _to_24h(match: re.Match) -> str:
    hour = int(match.group(1))
    if not 1 <= hour <= 12:
        return match.group(0)
    hour = hour % 12 + (12 if match.group(5) == "p" else 0)
    return f"{hour:02d}{match.group(2)}{match.group(3)}{match.group(4)}"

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
    stem = _TWELVE_HOUR.sub(_to_24h, stem)
    stem = _SHOOTOUT.sub("\uffff2", _OVERTIME.sub("\uffff1", stem))
    stem = _WORD.sub(_ordinal_word, stem)
    parts = _DIGITS.split(stem)
    return [[int(t) if i % 2 else t for i, t in enumerate(parts)], ext]
