"""P1-545 : catégorie d'âge du nom d'équipe (« U18 ») jamais lue comme score."""
import pytest

from services.scoreboard_ocr import parse_scoreboard_text


@pytest.mark.parametrize(
    "text, home, away, period, clock",
    [
        ("FRA U18 2 - 1 ESP U18 Q1 6:00", 2, 1, 1, 360),
        ("U20 3 4 Q2 5:00", 3, 4, 2, 300),
        ("fra u18 2 1 esp u18 q3 1:00", 2, 1, 3, 60),
        ("GRANVILLE U16 7 - 6 CNM U16 Q4 0:45", 7, 6, 4, 45),
        ("ITA U9 0 0 Q1 8:00", 0, 0, 1, 480),
        # Inchangés (non-régression)
        ("CNM 2 GWP 1 Q1 6:00", 2, 1, 1, 360),
        ("CNM2 GWP1 Q1 6:00", 2, 1, 1, 360),
    ],
)
def test_age_category_is_not_a_score(text, home, away, period, clock):
    r = parse_scoreboard_text(text)
    assert (r["home_score"], r["away_score"], r["period"], r["clock_seconds"]) == (home, away, period, clock)


def test_age_category_with_space_is_not_guessed_away():
    # « U 18 » séparé : ambigu, on ne retire rien (comportement inchangé, documenté).
    r = parse_scoreboard_text("U 18 2 1 Q1 6:00")
    assert r["numbers"][:3] == [18, 2, 1]


def test_u_alone_or_large_number_kept():
    # « U24 » ou plus n'est pas une catégorie d'âge courante : non retiré (pas de suppression aveugle).
    r = parse_scoreboard_text("U25 3 2 Q1 6:00")
    assert r["numbers"] == [25, 3, 2]
