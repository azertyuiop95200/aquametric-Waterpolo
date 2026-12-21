"""P2-577 : le rapport disait toujours « ordre gauche/droite du bandeau, équipes à confirmer », même quand les noms des
deux équipes du match étaient lus sur le bandeau, toujours dans le même ordre. Le côté de chaque équipe est maintenant
donné, avec sa preuve (texte lu) — seulement si la lecture est constante et répétée."""
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader

from services.analysis_diagnostics import analysis_diagnostics, scoreboard_sides
from services.scoreboard_ocr import match_team_names


def _row(second, home, away, text, conf=.8, **kw):
    row = {"second": second, "home_score": home, "away_score": away, "ocr_confidence": conf, "period": 2,
           "clock_seconds": 300 - second, "numbers": [home, away], "raw_text": text, "is_replay": False,
           "is_break": False, "is_final": False}
    row.update(kw)
    return row


NAMES = (["Granville Water-Polo"], ["CN Marseille"])
ROWS = [_row(10, 1, 0, "GWP 1 CNM 0 Q2 4:50"), _row(20, 1, 0, "GWP 1 CNM 0 Q2 4:40"),
        _row(30, 2, 0, "GWP 2 CNM 0 Q2 4:30"), _row(40, 2, 0, "GWP 2 CNM 0 Q2 4:20")]


def test_sides_given_when_names_read_in_constant_order():
    sides = scoreboard_sides(ROWS, NAMES)
    assert sides == {"left": "Granville Water-Polo", "right": "CN Marseille", "own_side": "left", "readings": 4,
                     "example": "GWP 1 CNM 0 Q2 4:50"}


def test_opponent_on_the_left():
    rows = [_row(s, 0, 1, f"CNM 0 GWP 1 Q2 {s}") for s in (10, 20, 30)]
    sides = scoreboard_sides(rows, NAMES)
    assert sides["left"] == "CN Marseille" and sides["right"] == "Granville Water-Polo" and sides["own_side"] == "right"


def test_full_names_and_prefixes_are_recognised():
    rows = [_row(s, 3, 2, f"GRANVILLE 3 MARSEILLE 2 {s}") for s in (10, 20, 30)]
    assert scoreboard_sides(rows, NAMES)["own_side"] == "left"


def test_one_reversed_reading_means_nothing_is_said():
    rows = ROWS + [_row(50, 0, 2, "CNM 0 GWP 2 Q2 4:10")]
    assert scoreboard_sides(rows, NAMES) is None


def test_too_few_readings_nothing_is_said():
    assert scoreboard_sides(ROWS[:2], NAMES) is None


def test_weak_replay_or_unnamed_readings_do_not_count():
    rows = [ROWS[0], ROWS[1], _row(50, 2, 0, "GWP 2 CNM 0", conf=.5), _row(60, 2, 0, "GWP 2 CNM 0", is_replay=True),
            _row(70, 2, 0, "HOME 2 AWAY 0 Q2 4:00"), _row(80, None, None, "GWP CNM")]
    assert scoreboard_sides(rows, NAMES) is None


def test_no_names_or_ambiguous_names_nothing_is_said():
    assert scoreboard_sides(ROWS, None) is None
    assert scoreboard_sides(ROWS, ([], ["CN Marseille"])) is None
    # Les deux équipes partagent un alias : impossible de dire qui est qui.
    assert scoreboard_sides(ROWS, (["CN Marseille"], ["CN Marseille"])) is None


def test_match_team_names_feed_the_sides():
    match = SimpleNamespace(team=SimpleNamespace(name="Granville Water-Polo", club=SimpleNamespace(name="GWP")),
                            opponent="CN Marseille")
    assert scoreboard_sides(ROWS, match_team_names(match))["left"] == "Granville Water-Polo"


def _render(diag, rows):
    env = Environment(loader=FileSystemLoader("templates"))
    return env.get_template("analysis_scoreboard_evidence.html").render(
        snapshot={"diagnostics": diag, "automatic": {"observations": rows, "candidates": []}, "verified_events": []})


def test_report_names_the_sides_with_proof():
    html = _render(analysis_diagnostics({"observations": ROWS}, [], team_names=NAMES), ROWS)
    assert "Dernier score relu : 2–0" in html
    assert 'id="scoreboardSides"' in html and "Gauche du bandeau : <strong>Granville Water-Polo</strong>" in html
    assert "droite : <strong>CN Marseille</strong>" in html and "sur 4 lectures" in html
    assert "« GWP 1 CNM 0 Q2 4:50 »" in html
    assert "équipes à confirmer" not in html


def test_report_keeps_teams_to_confirm_without_proof():
    html = _render(analysis_diagnostics({"observations": ROWS}, []), ROWS)
    assert "Ordre gauche/droite du bandeau, équipes à confirmer." in html and "scoreboardSides" not in html
    rows = ROWS + [_row(50, 0, 2, "CNM 0 GWP 2 Q2 4:10")]
    html = _render(analysis_diagnostics({"observations": rows}, [], team_names=NAMES), rows)
    assert "équipes à confirmer" in html and "scoreboardSides" not in html


def test_abbreviated_club_names_give_the_scoreboard_acronym():
    from services.scoreboard_ocr import _team_aliases
    assert "CNM" in _team_aliases("CN Marseille") and "SOR" in _team_aliases("SO Rouen")
    assert "GWP" in _team_aliases("Granville Water-Polo")


# --- Contrôle du score codé / de la feuille avec le tableau, équipes placées par leurs noms lus ---------------------
from analytics.app_bridge import score_check  # noqa: E402
from services.analysis_diagnostics import coded_team_side  # noqa: E402


def test_latest_score_carries_the_teams_read_on_the_scoreboard():
    latest = analysis_diagnostics({"observations": ROWS}, [], team_names=NAMES)["latest_repeated_score"]
    assert latest["left_team"] == "Granville Water-Polo" and latest["right_team"] == "CN Marseille"
    assert "left_team" not in analysis_diagnostics({"observations": ROWS}, [])["latest_repeated_score"]


def test_coded_team_side_maps_coding_names_to_the_scoreboard():
    ocr = {"left": 2, "right": 0, "left_team": "Granville Water-Polo", "right_team": "CN Marseille"}
    assert coded_team_side({"A": "Granville", "B": "Marseille"}, ocr) == "left"
    assert coded_team_side({"A": "CNM", "B": "GWP"}, ocr) == "right"
    assert coded_team_side({"A": "Notre équipe", "B": "Adversaire"}, ocr) is None
    assert coded_team_side({"A": "Granville", "B": "Marseille"}, {"left": 2, "right": 0}) is None


def test_inverted_coded_score_is_flagged_when_sides_are_proven():
    ocr = {"left": 3, "right": 2, "second": 300, "left_team": "GWP", "right_team": "CNM"}
    # Sans preuve des côtés : paire non ordonnée → concordant (inchangé).
    assert score_check({"A": 2, "B": 3}, ocr)["status"] == "concordant"
    check = score_check({"A": 2, "B": 3}, ocr, a_side="left")
    assert check["status"] == "ecart" and "équipe inverse" in check["message"] and "3–2" in check["message"]
    ok = score_check({"A": 3, "B": 2}, ocr, a_side="left")
    assert ok["status"] == "concordant" and "noms lus sur le bandeau" in ok["message"]
    assert score_check({"A": 2, "B": 3}, ocr, a_side="right")["status"] == "concordant"
    sheet = score_check({"A": 2, "B": 3}, ocr, source="feuille", a_side="left")
    assert sheet["status"] == "ecart" and "dans la feuille de totaux" in sheet["message"]


def test_draw_or_partial_scores_unchanged_by_sides():
    ocr = {"left": 2, "right": 2, "second": 300}
    assert score_check({"A": 2, "B": 2}, ocr, a_side="left")["status"] == "concordant"
    assert score_check({"A": 4, "B": 3}, {"left": 2, "right": 1}, a_side="left")["status"] == "partiel"
