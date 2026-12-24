"""P2-1265 : sonde de bout en bout (bandeau « GRA 5 - 4 LIL Q3 8:00 ») : Tesseract lisait « GRAS — 4 LIL » ou
« GRA6—-—S LIL » (score collé au nom, 5 lu S) → aucun score, et la 3e période restait sans score retenu. Avec les noms
connus du match seulement, le score collé au nom est décollé ; sans noms connus, rien ne change."""
from services.scoreboard_ocr import known_team_names, parse_scoreboard_text


def _read(text, names=(["Gra"], ["Lil"])):
    if names is None:
        p = parse_scoreboard_text(text)
    else:
        with known_team_names(*names):
            p = parse_scoreboard_text(text)
    return p.get("home_score"), p.get("away_score"), p.get("period"), p.get("clock_seconds")


def test_score_glued_after_or_before_known_name():
    assert _read("GRAS — 4 LIL Q3 8:00") == (5, 4, 3, 480)
    assert _read("GRA6—-—S LIL Q4 2:10") == (6, 5, 4, 130)
    assert _read("GRA 3 — 4LIL Q2 5:00") == (3, 4, 2, 300)
    assert _read("GRA 3 — SLIL Q2 5:00") == (3, 5, 2, 300)
    assert _read("GRA12-1OLIL Q1 6:00")[:2] == (12, 10)


def test_nothing_unglued_without_known_names_or_for_real_words():
    assert _read("GRAS — 4 LIL Q3 8:00", names=None)[:2] != (5, 4)
    # mot réel qui commence par un nom connu (« LILLE ») : inchangé
    assert _read("GRA 3 - 2 LILLE Q1 6:00", names=(["Gra"], ["Lil"]))[:2] == (3, 2)
    # nom connu entier (équipe « Gras ») : jamais décollé
    assert _read("GRAS 2 - 1 LIL Q1 6:00", names=(["Gras"], ["Lil"]))[:2] == (2, 1)
