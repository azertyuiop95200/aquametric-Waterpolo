"""P2-2080 (sonde 648 `sonde_deux_fichiers.py --lille-goal-unfilmed --q2-fige 20`) : 2ᵉ fichier ouvert sur un chrono
ARRÊTÉ (Q2 6:00 affiché 20 s avant l'engagement), durée de période non réglée, but de Lille pendant le début de Q2 non
filmé (1–0 → 1–1). Le début de Q2 « peut-être absent » n'était pas vu (la lecture suivante répétait 6:00, pas de décompte) :
la page Statistiques comptait le temps en tête « sur 4:40 de jeu filmé » (début de P2 non filmé inclus, Granville en tête
malgré le but de Lille) et disait « des buts des moments filmés manquent au codage ». Confirmation par la première lecture
de Q2 au chrono différent ; un chrono qui ne décompte jamais reste non confirmé."""
from services.analysis_diagnostics import analysis_diagnostics


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _two_parts(frozen, countdown=True):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89, 1, 0, 1, 0)]
    q2 = []
    for s in range(90, 180, 4):
        el = max(0, s - 90 - frozen) if countdown else 0
        q2.append(_obs(s, 2, 360 - el, 1, 1))
    return q1 + q2


def test_frozen_q2_clock_still_gives_assumed_start():
    d = analysis_diagnostics({"observations": _two_parts(20)}, [], team_names=("Granville", "Lille"))
    assert ("Début de Q2 peut-être absent de la vidéo : Q1 lue jusqu'à sa fin, puis Q2 lue dès 6:00 (saut de la vidéo) : "
            "2:00 de jeu non filmées si les périodes durent 8:00") in d["message"]
    assert "score lu 1–0 avant, 1–1 après" in d["message"]
    g = d["assumed_period_starts"][0]
    assert g["clock_after"] == 360 and g["score_after"] == [1, 1]


def test_never_counting_down_stays_unconfirmed():
    d = analysis_diagnostics({"observations": _two_parts(0, countdown=False)}, [])
    assert not d.get("assumed_period_starts")
    assert "Début de Q2 peut-être absent" not in d["message"]


def test_statistics_report_stops_lead_time_at_frozen_gap():
    from analytics.cli import assumed_period_starts
    rows = [{"periode": 1}, {"periode": 2}]
    got = assumed_period_starts(_two_parts(20), rows, 480)
    assert len(got) == 1 and got[0]["period"] == 1 and got[0]["clock_after"] == 360
