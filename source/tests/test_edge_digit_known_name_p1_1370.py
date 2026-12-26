"""P1-1370 : sigle connu lu seul avec un chiffre à la place de sa PREMIÈRE ou de sa DERNIÈRE lettre (« 3 6RA 1 LIL 2nd
5:23 » pour « 3 GRA 1 LIL », bandeau sans tiret à petites lettres 11 px, 360p CRF 44, zone détectée automatiquement) :
le 6 devenait le score de la seconde équipe (faux 3–6, 2 lectures sur 8)."""
import pytest

import services.scoreboard_ocr as so

TEAMS = (["GRANVILLE", "Granville"], ["LILLE", "Lille"])


def _parse(text, teams=True):
    if teams:
        with so.known_team_names(*TEAMS):
            return so.parse_scoreboard_text(text)
    return so.parse_scoreboard_text(text)


@pytest.mark.parametrize("text, pair", [
    ("3 6RA 1 LIL Znd 5:23", (3, 1)),   # lecture réelle du banc (G lu 6)
    ("3 6RA 1 LIL 2nd 5:89", (3, 1)),   # lecture réelle du banc
    ("LIL 3 GR4 1 5:00", (3, 1)),       # dernière lettre (A lu 4)
    ("2 GRA 1 LI1 2nd 5:00", (2, 1)),   # dernière lettre (L lu 1)
])
def test_edge_digit_in_known_name_is_never_a_score(text, pair):
    p = _parse(text)
    assert (p["home_score"], p["away_score"]) == pair


def test_without_team_names_nothing_is_guessed():
    p = _parse("3 6RA 1 LIL Znd 5:23", teams=False)
    assert (p["home_score"], p["away_score"]) == (3, 6)  # inchangé : sans les noms, rien n'est deviné


@pytest.mark.parametrize("text, pair", [
    ("5 GRA 6 LIL Q2 5:00", (5, 6)),    # vrais scores séparés des noms
    ("GRA 3 LIL 2 5:00", (3, 2)),
    ("GRA3-1LIL Q2 5:00", (3, 1)),      # score collé au nom : plus long que le nom, jamais touché
])
def test_real_scores_untouched(text, pair):
    p = _parse(text)
    assert (p["home_score"], p["away_score"]) == pair


def test_only_lookalike_digit_and_exact_length():
    aliases = ["GRA", "LIL"]
    assert so._edge_digit_name("6RA", aliases) == "GRA"
    assert so._edge_digit_name("3RA", aliases) is None      # 3 ne ressemble pas à G
    assert so._edge_digit_name("36RA", aliases) is None     # plus long que le nom
    assert so._edge_digit_name("6R4", aliases) is None      # deux chiffres
    # le reste est lui-même un nom connu : jamais retouché
    assert so._edge_digit_name("1RA", ["LRA", "RA"]) is None
