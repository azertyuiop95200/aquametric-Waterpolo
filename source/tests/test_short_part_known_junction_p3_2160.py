"""P3-2160 (sonde 656 `sonde_youtube_capture.py --duree 7 --parties 2 --sans-but-lille --xml --tableaux ecart --vitesse 1`) :
lien YouTube en 2 parties, partie 1 capturée seulement sur 0:50, durée de période réglée (7:00). Le diagnostic donne déjà
la jonction « P1 0:40 → P2 1:30 (au moins 5:30 non filmées) » ; la page Statistiques la disait « absente de la vidéo » /
« non filmé » sans dire que sa première partie (fin de la partie 1 du lien) est dans le lien, pas encore capturée, alors
que la page résultat demande de la recapturer."""
from analytics.cli import generate_report, short_part_gaps
from services.analysis_diagnostics import short_captured_parts


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 51, 2)]
       + [_obs(s, 2, 90 - (s - 90), 1, 1 if s >= 130 else 0) for s in range(90, 180, 4)])
SHORT = short_captured_parts(OBS, [{"part": 1, "offset_s": 0, "captured_s": 50, "duration_s": 90}])
KNOWN = {"kind": "period_junction", "period": 1, "clock_before": 40, "clock_after": 90, "second_before": 50.0,
         "second_after": 90.0, "score_before": [1, 0], "score_after": [1, 0], "missing_play_s": 330.0, "length_set": True}
CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,0:50,B,9,tir,but\n"


def test_known_gap_marked_partly_uncaptured_without_duplicate():
    known = [dict(KNOWN)]
    assert short_part_gaps(SHORT, 420, known=known, length_set=True) == []
    assert known[0]["uncaptured_end"] == 1
    assert "uncaptured_end" not in KNOWN  # le dict d'origine (meta) n'est pas modifié


def test_stats_page_says_end_of_part_not_captured():
    meta = {"observations_tableau": OBS, "cote_equipe_a": "left", "parties_capture_courte": SHORT,
            "trous_video": [dict(KNOWN)], "duree_periode_reglee": True}
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta, period_s=420)
    assert not errors
    assert "P1 0:40 → P2 1:30 (dont la fin de la partie 1 du lien, pas encore capturée)" in html
    assert "non vu (6:10 de jeu au chrono, dont au moins 5:30 non filmées, non codé)" in html
    assert "1:30 non filmé (" not in html


def test_without_short_part_unchanged():
    meta = {"observations_tableau": OBS, "cote_equipe_a": "left", "trous_video": [dict(KNOWN)],
            "duree_periode_reglee": True}
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta, period_s=420)
    assert "pas encore capturée" not in html and "P1 0:40 → P2 1:30 non filmé" in html
