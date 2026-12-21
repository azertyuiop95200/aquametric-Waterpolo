"""P1-576 : grille 2×2 lue ligne par ligne avec le libellé de période intercalé entre les deux équipes.

Avant : « 3:12 CNM 4 PART 2 GWP 3 », « CNM 4 KWARTA 2 GWP 3 3:12 » → 4–2 fabriqué (le numéro de la période devenait le
score à l'extérieur). Sans connaître les équipes, « PART » ne se distingue pas d'un nom d'équipe ; avec les noms du match
(``known_team_names``), le numéro est retiré et seul le score qui suit les deux noms est accepté.
"""
from pathlib import Path

import pytest

import services.scoreboard_ocr as ocr
from services.scoreboard_ocr import known_team_names, parse_scoreboard_text

HOME = "Cercle des Nageurs de Marseille"
AWAY = "Granville Water Polo"


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text,expected", [
    ("3:12 CNM 4 PART 2 GWP 3", (None, 192, 4, 3)),
    ("CNM 4 PART 2 GWP 3 3:12", (None, 192, 4, 3)),
    ("CNM 4 KWARTA 2 GWP 3 3:12", (None, 192, 4, 3)),
    ("CNM 4 SET 2 3:12 GWP 3", (None, 192, 4, 3)),
    ("CNM 4 NEPUOG 2 GWP 3 3:12", (None, 192, 4, 3)),
    ("CNM 10 TEMPO 4 GWP 9 3:12", (None, 192, 10, 9)),
    # Statistique intercalée : jamais un score non plus.
    ("CNM 4 TOL 2 GWP 3 3:12", (None, 192, 4, 3)),
    # Noms complets, ordre inversé sur le bandeau : ordre du bandeau conservé.
    ("GRANVILLE 4 PART 2 MARSEILLE 3 3:12", (None, 192, 4, 3)),
    # Libellé avant les équipes empilées (P1-575) : toujours juste avec les noms.
    ("KWARTA 2 3:12 CNM 4 GWP 3", (None, 192, 4, 3)),
    ("3:12 PART 2 CNM 4 GWP 3", (None, 192, 4, 3)),
    # Équipe à l'extérieur écrite en entier, statistique reconnue : score lu dans l'ordre du bandeau.
    ("GRANVILLE 2 3:12 CNM 4 SHOTS 3", (None, 192, 2, 4)),
])
def test_label_between_known_teams_is_never_a_score(text, expected):
    with known_team_names(HOME, AWAY):
        assert _key(text) == expected


@pytest.mark.parametrize("text", [
    "CNM 4 PART 7 GWP 3 3:12",   # 7 n'est pas un numéro de période : ambigu → aucun score
    "CNM 4 X 2 GWP 3 3:12",      # libellé d'une lettre : ambigu → aucun score
    "KWARTA 2 3:12 CNM 4 GWP 3 28",  # possession non étiquetée en plus : 2–4 fabriqué avant → aucun score
])
def test_ambiguous_extra_number_with_known_teams_gives_no_score(text):
    with known_team_names(HOME, AWAY):
        r = parse_scoreboard_text(text)
    assert r["home_score"] is None and r["away_score"] is None
    assert r["clock_seconds"] == 192


@pytest.mark.parametrize("text,expected", [
    ("CNM 4 3:12 GWP 3", (None, 192, 4, 3)),
    ("CNM 4 GWP 3 SC 21 3:12", (None, 192, 4, 3)),
    ("3:12 CNM 4 Q2 GWP 3", (2, 192, 4, 3)),
    ("CNM 4-3 GWP Q2 3:12", (2, 192, 4, 3)),
    ("CNM 4 3 GWP 3:12", (None, 192, 4, 3)),
    ("Q3 5:40 CNM 0 - 0 GWP", (3, 340, 0, 0)),
])
def test_ordinary_boards_unchanged_with_known_teams(text, expected):
    with known_team_names(HOME, AWAY):
        assert _key(text) == expected
    assert _key(text) == expected


def test_without_team_names_interleaved_label_is_left_unchanged():
    # Sans noms : comportement historique (aucune nouvelle devinette) ; le contexte est bien retiré à la sortie.
    with known_team_names(HOME, AWAY):
        pass
    assert ocr._KNOWN_TEAMS.get() is None
    assert _key("3:12 CNM 4 PART 2 GWP 3")[1] == 192


@pytest.mark.parametrize("home,away", [
    ("", AWAY),
    (HOME, ""),
    ("Marseille", "CN Marseille"),  # alias partagé : inutilisable
])
def test_unusable_team_names_disable_the_rule(home, away):
    with known_team_names(home, away):
        assert ocr._KNOWN_TEAMS.get() is None


def test_team_aliases_cover_initials_and_words_but_not_stat_labels():
    assert {"CNM", "MARSEILLE"} <= ocr._team_aliases(HOME)
    assert {"GWP", "GRANVILLE"} <= ocr._team_aliases(AWAY)
    assert "POLO" not in ocr._team_aliases(AWAY)
    assert "SC" not in ocr._team_aliases("SC Tours")


def test_video_pipelines_pass_match_team_names():
    root = Path(__file__).resolve().parents[1]
    for rel in ("services/rapid_match_analysis.py", "services/live_frame_match_analysis.py",
                "services/mosaic_match_analysis.py"):
        assert "with known_team_names(" in (root / rel).read_text(encoding="utf-8"), rel
    # P1-875 : main.py ne lit plus le tableau lui-même (il lance l'analyse complète). Tout autre fichier qui le lirait
    # directement doit passer les noms des équipes.
    readers = [p for p in (*root.glob("*.py"), *(root / "services").glob("*.py"))
               if p.name != "scoreboard_ocr.py" and "sample_scoreboard_observations(" in p.read_text(encoding="utf-8")]
    assert readers and all("with known_team_names(" in p.read_text(encoding="utf-8") for p in readers), readers


def test_match_team_names_reads_real_match_model():
    # Le modèle Match n'a pas de home_team / away_team : équipe suivie (+ club) et adversaire.
    from models import Club, Match, Team

    match = Match(opponent="Granville Water Polo",
                  team=Team(name="Seniors Dames", club=Club(name="Cercle des Nageurs de Marseille")))
    own, opponent = ocr.match_team_names(match)
    assert own == ["Seniors Dames", "Cercle des Nageurs de Marseille"]
    assert opponent == ["Granville Water Polo"]
    with known_team_names(*ocr.match_team_names(match)):
        assert _key("3:12 CNM 4 PART 2 GWP 3") == (None, 192, 4, 3)
        # Adversaire à gauche du bandeau : ordre du bandeau conservé.
        assert _key("3:12 GWP 3 PART 2 CNM 4") == (None, 192, 3, 4)


def test_match_team_names_tolerates_missing_team():
    from types import SimpleNamespace

    assert ocr.match_team_names(SimpleNamespace(opponent="GWP", team=None)) == ([], ["GWP"])
    with known_team_names(*ocr.match_team_names(SimpleNamespace(opponent="GWP", team=None))):
        assert ocr._KNOWN_TEAMS.get() is None
