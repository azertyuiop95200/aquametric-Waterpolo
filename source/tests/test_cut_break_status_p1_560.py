"""P1-560 : écran de pause plus large que la zone apprise (statut coupé : « QUARTER BRI », « HALF TIM », « END OF »).

Le score de l'écran de pause n'était jamais lu → la relecture dense s'arrêtait sur la pause et les buts autour d'elle
restaient fondus dans de larges fenêtres. Sonde OCR Tesseract réelle (8 écrans de pause coupés × fond sombre/clair) :
0/16 scores lus avant, 14/16 après, 0 fabriqué (« HALF » seul reste ambigu : non lu).
"""
import pytest

from services.autonomous_engine import _status_kind, infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"], r["is_break"]


@pytest.mark.parametrize("text,score", [
    ("CNM 1-1GWP QUARTER BRI", (1, 1)),
    ("CNM 1—1 GWP QUARTER BRE.", (1, 1)),
    ("CNM 5-3 GWP QUARTER B", (5, 3)),
    ("CNM 2—1 GWP HALF TIM", (2, 1)),
    ("CNM 2-1 GWP HALF TI", (2, 1)),
    ("CNM 3-2 GWP END OF |", (3, 2)),
    ("CNM 2—2 GWP END OF", (2, 2)),
    ("CNM 2-1 GWP END OF QUA", (2, 1)),
    ("CNM 4—4 GWP FIN DU", (4, 4)),
    ("CNM 2-1 GWP FIN DU 1ER QUA", (2, 1)),
    ("CNM O—1 GWP MI-TEMPS 3:0", (0, 1)),
    ("CNM 2-1 GWP MI-TEM", (2, 1)),
    ("CNM 1-1 GWP QUARTER BREAK 0:4", (1, 1)),
])
def test_cut_break_status_keeps_pause_score(text, score):
    r = parse_scoreboard_text(text)
    assert (r["home_score"], r["away_score"]) == score
    assert r["is_break"] is True
    assert r["clock_seconds"] is None
    assert _status_kind({**r, "second": 0.0}) == "break"


@pytest.mark.parametrize("text", [
    "CNM 6-5 GWP HALF",            # « HALF » seul : peut être « 1ST HALF » coupé, ambigu
    "CNM 1-1 GWP QUARTER I",       # « QUARTER 1 » mal lu : jamais un statut
    "CNM 1-1 GWP QUARTER T",
    "CNM 3 2 GWP HALF TI",         # sans tiret : règle historique, rien deviné
    "CNM 1-1 GWP QUARTER BRI 7",   # nombre de plus : rien deviné
])
def test_ambiguous_cut_status_gives_no_score(text):
    r = parse_scoreboard_text(text)
    assert (r["home_score"], r["away_score"]) == (None, None)


@pytest.mark.parametrize("text,expected", [
    ("Q2 5:00 CNM 1-1 BRI", (2, 300, 1, 1, False)),          # équipe « BRI… » en jeu : pas une pause
    ("Q1 7:59 BREST 0 0 GWP", (1, 479, 0, 0, False)),
    ("Q3 4:00 CNM 2-1 GWP QUARTER BREAK", (3, 240, 2, 1, True)),
    ("CNM 1-1 GWP 1ST QUARTER", (1, None, 1, 1, False)),
    ("Q4 1:30 HALFORD 2 1 GWP", (4, 90, 2, 1, False)),
])
def test_live_banners_unchanged(text, expected):
    assert _key(text) == expected


def test_cut_status_in_middle_of_text_is_not_a_break():
    # Le statut coupé n'est reconnu qu'en FIN de lecture.
    assert parse_scoreboard_text("QUARTER BR Q2 5:00 CNM 1-1 GWP")["is_break"] is False


def _truth_with_cut_break(goals, pause=(60.0, 85.0)):
    def read_at(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        if pause[0] <= second < pause[1]:
            return {"second": second, **parse_scoreboard_text(f"CNM {h}-{a}GWP QUARTER BRI")}
        q, clock = (1, 480 - int(second)) if second < pause[0] else (2, 480 - int(second - pause[1]))
        return {"second": second, **parse_scoreboard_text(f"Q{q} {clock // 60}:{clock % 60:02d} CNM {h}-{a} GWP")}
    return read_at


def test_goals_around_a_cut_pause_screen_are_reread_on_both_sides():
    goals = [(58.0, "h"), (59.5, "a"), (87.0, "h"), (140.0, "a")]
    read = _truth_with_cut_break(goals)
    sparse = [read(s) for s in (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)]
    refined = refine_observations(sparse, read, budget=40)
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 4  # avant : écran de pause sans score → buts fondus autour de la pause
    for w in windows:
        start, end = w.evidence["bracket_start_second"], w.evidence["bracket_end_second"]
        assert end - start <= 4.0
        assert not (60.0 <= start and end <= 85.0)
