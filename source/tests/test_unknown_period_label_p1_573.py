"""P1-573 : libellé de période dans une langue non reconnue, et ordinal « º » lu « O » collé au numéro.

Avant : « NEPMOA 2 3:12 CNM 4 3 GWP » (« ПЕРИОД 2 » lu par Tesseract en lettres latines), « SET 2 … », « PART 2 … »,
« KWARTA 2 … », « 2E KWART … », « 2-Я ЧЕТВЕРТЬ … » fabriquaient 2–4 (le numéro de la période devenait le score à
domicile) ; « NEPIOAO2 2 … » (« ΠΕΡΙΟΔΟΣ 2 », Σ lu « 2 ») donnait 2–2 ; « 4O CUARTO … » (« 4º » lu « 4O ») donnait 40–4.
Le numéro est retiré seulement quand il est le seul nombre avant le chrono, accompagné d'un mot, et que le bandeau
« NOM a b NOM » / « NOM a-b » suit le chrono. Période laissée inconnue : rien deviné.
"""
import pytest

from services.autonomous_engine import infer_candidates
from services.scoreboard_ocr import parse_scoreboard_text
from services.scoreboard_refine import refine_observations


def _key(text):
    r = parse_scoreboard_text(text)
    return r["period"], r["clock_seconds"], r["home_score"], r["away_score"]


@pytest.mark.parametrize("text,expected", [
    # Lectures Tesseract RÉELLES de bandeaux cyrilliques / grecs (sonde du passage 335).
    ("NEPUOG 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("NEPIOAO2 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("2-A YMETBEPTb 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    # Autres langues (néerlandais, polonais, roumain, croate…) et libellés génériques.
    ("NEPMOA 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("SET 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("PART 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("ROUND 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("KWARTA 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("KWART 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("2E KWART 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("SFERT 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("TEMPS 2 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("2-Я ЧЕТВЕРТЬ 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    ("SET 2 3:12 CNM 4-3 GWP", (None, 192, 4, 3)),
    # Ordinal « º » lu « O » / « 0 » collé au numéro : 40–4 / 30 jamais.
    ("4O CUARTO 3:12 CNM 4 3 GWP", (4, 192, 4, 3)),
    ("3O PERIODO 3:12 CNM 4 3 GWP", (3, 192, 4, 3)),
    ("30 PERIODO 3:12 CNM 4 3 GWP", (3, 192, 4, 3)),
    ("20 TEMPO 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
])
def test_unknown_period_label_is_never_a_score(text, expected):
    assert _key(text) == expected


@pytest.mark.parametrize("text,expected", [
    # Score de part et d'autre du chrono : le chiffre devant le chrono EST le score.
    ("CNM 4 3:12 3 GWP", (None, 192, 4, 3)),
    ("CNM 4 3:12 GWP 3", (None, 192, 4, 3)),
    ("HOME 2 3:12 AWAY 1", (None, 192, 2, 1)),
    # Chrono de possession non étiqueté après le score : règle historique.
    ("CNM 3 3:12 GWP 2 12", (None, 192, 3, 2)),
    # Libellés reconnus : inchangés.
    ("Q2 3:12 CNM 4 3 GWP", (2, 192, 4, 3)),
    ("CUARTO 2 3:12 CNM 4 3 GWP", (2, 192, 4, 3)),
    ("4º CUARTO 3:12 CNM 4 3 GWP", (4, 192, 4, 3)),
    ("CNM 4-3 GWP Q2 3:12", (2, 192, 4, 3)),
    ("FINAL 3:12 CNM 4 3 GWP", (None, 192, 4, 3)),
    # « PERIODO » suivi de son propre numéro : le « 30 » devant n'est pas un ordinal collé.
    ("30 PERIODO 2 3:12 CNM 4 3 GWP", (2, 192, 4, 3)),
])
def test_other_layouts_unchanged(text, expected):
    assert _key(text) == expected


def test_cyrillic_broadcast_match_no_fabricated_score():
    goals = [(30.0, "h"), (100.0, "a"), (140.0, "h")]

    def read(second):
        h = sum(1 for t, side in goals if side == "h" and second >= t)
        a = sum(1 for t, side in goals if side == "a" and second >= t)
        q, clock = (1, 480 - int(second)) if second < 80 else (2, 480 - int(second - 80))
        return {"second": second,
                **parse_scoreboard_text(f"NEPUOG {q} {clock // 60}:{clock % 60:02d} CNM {h} {a} GWP")}

    sparse = [read(s) for s in (0.0, 13.3, 26.6, 39.9, 53.2, 66.6, 79.9, 93.2, 106.5, 119.8, 133.1, 146.4, 159.8)]
    refined = refine_observations(sparse, read, budget=40)
    # Avant : 1–0, 1–1, 2–1, 2–2… fabriqués avec le numéro de la période.
    assert {(r["home_score"], r["away_score"]) for r in refined if r.get("home_score") is not None} <= {
        (0, 0), (1, 0), (1, 1), (2, 1)}
    windows = [c for c in infer_candidates(refined, [])
               if c.event_type.startswith(("score_change_window", "goal_candidate"))]
    assert len(windows) == 3
