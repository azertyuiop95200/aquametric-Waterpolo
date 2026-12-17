"""P1-574 : libellé de période (non reconnu) + numéro AVANT le bandeau « NOM a b NOM », chrono ailleurs.

Avant : « KWARTA 2 CNM 4 3 GWP 3:12 », « 3:12 SET 2 CNM 4 3 GWP », « NEPUOG 2 CNM 4 3 GWP 3:12 » fabriquaient 2–4 : le
numéro de la période devenait le score à domicile. Trois nombres : un numéro 1–4 isolé entre deux mots, puis une paire
côte à côte ENCADRÉE par deux noms → la paire est le score. Période laissée inconnue : rien deviné.
"""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text,expected", [
    ("KWARTA 2 CNM 4 3 GWP 3:12", (None, 192, 4, 3)),
    ("3:12 KWARTA 2 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("NEPUOG 2 CNM 4 3 GWP 3:12", (None, 192, 4, 3)),
    ("NEPUOG 2\nCNM 4 3 GWP\n3:12", (None, 192, 4, 3)),
    ("SET 3 CNM 10 9 GWP 0:45", (None, 45, 10, 9)),
    # Lectures Tesseract RÉELLES (sonde du passage 335) : « ПЕРИОД 2 », « ΠΕΡΙΟΔΟΣ 3 » (Σ lu « 2 » collé au mot).
    ("NEPUOD 2 CNM 4 3 GWP 3:12", (None, 192, 4, 3)),
    ("NEPIOAO2 3 CNM 4 3 GWP 3:12", (None, 192, 4, 3)),
])
def test_label_number_before_team_score_is_never_a_score(text, expected):
    assert _key(text) == expected


@pytest.mark.parametrize("text,expected", [
    # Chrono de possession non étiqueté APRÈS le score, sans nom derrière : règle historique.
    ("CNM 3 GWP 2 12 3:12", (None, 192, 3, 2)),
    # Libellés reconnus : inchangés.
    ("PERIODO 2 CNM 4 3 GWP 3:12", (2, 192, 4, 3)),
    ("Q2 3:12 CNM 4 3 GWP", (2, 192, 4, 3)),
    # Bandeau classique : inchangé.
    ("CNM 4 3 GWP 3:12", (None, 192, 4, 3)),
])
def test_other_layouts_unchanged(text, expected):
    assert _key(text) == expected
