"""P1-572 : libellés de quart-temps des bandeaux étrangers (italien, espagnol, allemand, hongrois, serbo-croate).

Avant : « PERIODO 2 3:12 CNM 4 3 GWP », « 2º CUARTO … », « CUARTO 2 … », « VIERTEL 2 … », « 2° TEMPO … », « TEMPO 2 … »,
« 3° PERIODO … », « 2ÈME 3:12 … » fabriquaient 2–4 (ou 3–4) : le numéro de la période devenait le score de l'équipe à
domicile ; « 2. VIERTEL », « 2. NEGYED », « 2. ČETVRTINA » donnaient une période inconnue. Quart-temps nommé (PERIODO,
CUARTO, VIERTEL, NEGYED, ČETVRTINA) → Q{n} ; « TEMPO » (quart en water-polo italien, mais mi-temps au football) et un
ordinal seul (« 2ÈME » devant le chrono) : libellé retiré, période inconnue (rien deviné).
"""
import pytest

from services.autonomous_engine import infer_candidates, infer_periods
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"], r["is_break"]


@pytest.mark.parametrize("text,expected", [
    ("PERIODO 2 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("3° PERIODO 3:12 CNM 4 3 GWP", (3, 192, 4, 3, False)),
    ("3º PERIODO 3:12 CNM 4 3 GWP", (3, 192, 4, 3, False)),
    ("2º CUARTO 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("CUARTO 2 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("VIERTEL 2 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2. VIERTEL 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2. NEGYED 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2. ČETVRTINA 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2. CETVRTINA 3:12 CNM 4-3 GWP", (2, 192, 4, 3, False)),
    ("CNM 4 3 GWP PERIODO 2 3:12", (2, 192, 4, 3, False)),
    # « TEMPO » : quart en water-polo italien, mi-temps au football → libellé retiré, période inconnue.
    ("2° TEMPO 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("TEMPO 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    # Ordinal seul devant le chrono : jamais un score.
    ("2ème 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    ("1ER 5:40 CNM 1 0 GWP", (None, 340, 1, 0, False)),
])
def test_foreign_quarter_label_is_never_a_score(text, expected):
    assert _key(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("2ND PERIOD 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("PERIOD 3 3:12 CNM 4 3 GWP", (3, 192, 4, 3, False)),
    ("2E PERIODE 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("QUARTER 2 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2ND 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("Q2 3:12 CNM 4 3 GWP", (2, 192, 4, 3, False)),
    ("2E MI-TEMPS 3:12 CNM 4 3 GWP", (None, 192, 4, 3, False)),
    # Le chiffre des minutes du chrono n'est jamais pris pour le numéro de période.
    ("PERIODO 2:31 CNM 4-3 GWP", (None, 151, 4, 3, False)),
    ("CUARTO 3:12 CNM 4-3 GWP", (None, 192, 4, 3, False)),
    # Score d'un nom d'équipe sans libellé : inchangé.
    ("CNM 4 3 GWP 3:12", (None, 192, 4, 3, False)),
])
def test_other_labels_unchanged(text, expected):
    assert _key(text) == expected


def test_italian_broadcast_match_goals_and_periods():
    goals = [(30.0, "h"), (100.0, "a"), (140.0, "h")]

    def read(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        q, clock = (1, 480 - int(second)) if second < 80 else (2, 480 - int(second - 80))
        return {"second": second,
                **parse_scoreboard_text(f"PERIODO {q} {clock // 60}:{clock % 60:02d} CNM {h} {a} GWP")}

    sparse = [read(s) for s in (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)]
    refined = refine_observations(sparse, read, budget=40)
    # Avant : 1–1, 2–1, 2–2… fabriqués avec le numéro de la période.
    assert {(r["home_score"], r["away_score"]) for r in refined if r.get("home_score") is not None} <= {
        (0, 0), (1, 0), (1, 1), (2, 1)}
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 3
    assert [p["period"] for p in infer_periods(refined, 160.0)] == [1, 2]
