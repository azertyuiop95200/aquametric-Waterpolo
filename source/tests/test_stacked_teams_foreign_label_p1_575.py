"""P1-575 : bandeau en deux lignes (équipes empilées « NOM a » / « NOM b ») avec libellé de période étranger.

Avant (lectures Tesseract RÉELLES, sonde du passage 336) : « KWARTA 2 CNM 4 3:12 GWP 3 », « SET 2 CNM 4 3:12 GWP 3 »
→ 2–4 fabriqué (le numéro de la période devenait le score à domicile) ; « CNM 4 GWP 3 TEMPO 2 3:12 » → 4–2 (le score 3
pris pour l'ordinal de « 3 TEMPO » et retiré). Période laissée inconnue : rien deviné.
"""
import pytest

from services.autonomous_engine import infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text,expected", [
    # Lectures Tesseract RÉELLES (panneau libellé / chrono à gauche, équipes empilées à droite).
    ("KWARTA 2 CNM 4 3:12 GWP 3", (None, 192, 4, 3)),
    ("SET 2 CNM 4 3:12 GWP 3", (None, 192, 4, 3)),
    ("CNM 4 GWP 3 TEMPO 2 3:12", (None, 192, 4, 3)),
    ("CNM 4 GWP 3 TEMPO 1 5:40", (None, 340, 4, 3)),
    # Lecture panneau par panneau, chrono avant / après / au milieu.
    ("KWARTA 2 3:12 CNM 4 GWP 3", (None, 192, 4, 3)),
    ("KWARTA 2 CNM 4 GWP 3 3:12", (None, 192, 4, 3)),
    ("3:12 PART 2 CNM 4 GWP 3", (None, 192, 4, 3)),
    ("NEPUOG 2 3:12 CNM 4 GWP 3", (None, 192, 4, 3)),
    ("2E KWART 3:12 CNM 4 GWP 3", (None, 192, 4, 3)),
    ("SET 2 3:12 CNM 10 GWP 9", (None, 192, 10, 9)),
    ("GRANVILLE 2 3:12 CNM 4 GWP 3", (None, 192, 4, 3)),
])
def test_period_number_before_stacked_teams_is_never_a_score(text, expected):
    assert _key(text) == expected


@pytest.mark.parametrize("text,expected", [
    # Score de part et d'autre du chrono, nom d'équipe de 3 lettres devant : rien changé.
    ("CNM 2 3:12 GWP 4 SHOTS 3", (None, 192, 2, 4)),
    ("CNM 2 3:12 GWP 4 TOL 3", (None, 192, 2, 4)),
    ("GRANVILLE 2 3:12 CNM 4 SHOTS 3", (None, 192, 2, 4)),
    ("HOME 2 3:12 AWAY 1", (None, 192, 2, 1)),
    ("CNM 3 3:12 GWP 2 12", (None, 192, 3, 2)),
    # Libellés reconnus : inchangés.
    ("Q2 3:12 CNM 4 GWP 3", (2, 192, 4, 3)),
    ("CNM 4 GWP 3 Q2 3:12", (2, 192, 4, 3)),
    ("PERIODO 2 3:12 CNM 4 GWP 3", (2, 192, 4, 3)),
    ("TEMPO 2 3:12 CNM 4 GWP 3", (None, 192, 4, 3)),
    ("2° TEMPO 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("CNM 4 GWP 3 2° TEMPO 3:12", (None, 192, 4, 3)),
    ("20 TEMPO 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
])
def test_other_layouts_unchanged(text, expected):
    assert _key(text) == expected


@pytest.mark.parametrize("label", ["KWARTA {q}", "CNM {h} GWP {a} TEMPO {q}"])
def test_stacked_foreign_broadcast_match_no_fabricated_score(label):
    goals = [(30.0, "h"), (100.0, "a"), (140.0, "h")]

    def read(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        q, clock = (1, 480 - int(second)) if second < 80 else (2, 480 - int(second - 80))
        clk = f"{clock // 60}:{clock % 60:02d}"
        text = (f"KWARTA {q} CNM {h} {clk} GWP {a}" if label.startswith("KWARTA")
                else f"CNM {h} GWP {a} TEMPO {q} {clk}")
        return {"second": second, **parse_scoreboard_text(text)}

    sparse = [read(s) for s in (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)]
    refined = refine_observations(sparse, read, budget=40)
    assert {(r["home_score"], r["away_score"]) for r in refined if r.get("home_score") is not None} <= {
        (0, 0), (1, 0), (1, 1), (2, 1)}
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 3
