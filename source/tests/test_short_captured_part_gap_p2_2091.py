"""P2-2091 (sonde 649 `sonde_youtube_capture.py --parties 2 --xml --recapture courte-apres --recapture-partie 1 --tableaux
mt-ecart --vitesse 1`) : lien YouTube en 2 parties, partie 1 recapturée plus courte (0:28 sur 1:30, seule gardée), match
codé. La page Statistiques comptait le passage non capturé (P1 1:02 → fin de la partie 1, puis début de P2 jusqu'à P2 1:30,
but de Granville codé dedans) comme du jeu filmé : « temps en tête Granville 8:10, égalité 7:50 (sur 16:00 de jeu …) ».
Désormais ce passage est un morceau absent du déroulé, dit « pas encore capturé » (il est dans le lien)."""
from analytics.cli import generate_report, short_part_gaps
from services.analysis_diagnostics import short_captured_parts


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 0, 0) for s in range(0, 29, 2)]
       + [_obs(s, 2, 90 - (s - 90), 1, 1 if s >= 130 else 0) for s in range(90, 180, 4)])
SHORT = short_captured_parts(OBS, [{"part": 1, "offset_s": 0, "captured_s": 28, "duration_s": 90}])
CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,0:50,B,9,tir,but\n"


def test_short_part_reports_bounding_readings():
    assert SHORT[0]["read_before"] == {"period": 1, "clock": 62, "second": 28.0}
    assert SHORT[0]["read_after"] == {"period": 2, "clock": 90, "second": 90.0}
    assert SHORT[0]["score_before"] == [0, 0] and SHORT[0]["score_after"] == [1, 0]


def test_uncaptured_passage_is_left_out_of_time_in_lead():
    meta = {"observations_tableau": OBS, "cote_equipe_a": "left", "parties_capture_courte": SHORT}
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta)
    assert not errors
    # 0:28 à 0–0, puis P2 1:30 → 0:50 Granville en tête (0:40), 0:50 → 0:00 à égalité : 8:10 en tête était faux
    assert "Granville 0:40, Lille 0:00" in html
    # P2-2291 : seule la fin de la partie 1 est dans le lien (pas encore capturée) ; le début de P2 n'est dans aucun lien
    assert "hors 7:32 non filmées si les périodes durent 8:00 où le score a changé" in html
    assert "P1 1:02 → P2 1:30 (dont la fin de la partie 1 du lien, pas encore capturée)" in html
    assert "au moins 2:32 de jeu, 7:32 si les périodes durent 8:00" in html  # 1:02 de P1 + au moins 1:30 de P2
    assert "Granville 8:10" not in html


def test_without_short_part_the_passage_was_counted():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"observations_tableau": OBS,
                                                                          "cote_equipe_a": "left"})
    assert "pas encore capturée" not in html


def test_gap_kinds_and_no_duplicate():
    same = [dict(SHORT[0], read_after={"period": 1, "clock": 20, "second": 90.0})]
    assert short_part_gaps(same, 480)[0]["kind"] is None
    assert short_part_gaps(same, 480)[0]["missing_play_s"] == 42
    junction = short_part_gaps(SHORT, 480)[0]
    assert junction["kind"] == "period_junction" and junction["assumed_length"] == 480 and junction["sure"]
    assert "assumed_length" not in short_part_gaps(SHORT, 480, length_set=True)[0]
    full = [dict(SHORT[0], read_after={"period": 2, "clock": 475, "second": 90.0})]
    assert short_part_gaps(full, 480)[0]["kind"] == "period_end"
    # morceau déjà donné par le diagnostic (même lecture de départ) : jamais deux fois
    assert short_part_gaps(SHORT, 480, known=[{"kind": "period_end", "second_before": 28.0}]) == []
    assert short_part_gaps([dict(SHORT[0], score_after=None)], 480) == []


def test_partial_capture_same_score_says_not_seen():
    """Lacune 648 (2) : partie 1 arrêtée à 0:50 (après le but de Granville), partie 2 ouverte à P2 1:30 au même score."""
    obs = ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 51, 2)]
           + [_obs(s, 2, 90 - (s - 90), 1, 1 if s >= 130 else 0) for s in range(90, 180, 4)])
    short = short_captured_parts(obs, [{"part": 1, "offset_s": 0, "captured_s": 50, "duration_s": 90}])
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"),
                              meta={"observations_tableau": obs, "cote_equipe_a": "left", "parties_capture_courte": short})
    assert ("dont 7:10 non filmées si les périodes durent 8:00 (au moins 2:10) où le score lu au tableau n'a pas changé "
            "(P1 0:40 → P2 1:30 (dont la fin de la partie 1 du lien, pas encore capturée))") in html  # P2-2291
