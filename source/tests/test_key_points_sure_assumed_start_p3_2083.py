"""P3-2083 (sonde 648 `sonde_youtube_capture.py --parties 2 --vitesse 2 --xml --tableaux ecart --feuilles ecart`) : lien
YouTube commencé à Q1 1:30 (début de Q1 SÛREMENT absent : aucune période ne dure 1:30, durée non réglée) puis Q2 lue dès 1:30 :
les points clés disaient « Début de P2 → P2 1:30 non filmé (…) : meilleure période et régularité ci-dessus comparent une
période incomplète à des périodes entières », P1 comptée entière alors que le déroulé dit « début de P1 non filmé ».
Début « peut-être » non filmé (chrono lu plus long que la plus courte période) : rien n'est affirmé (inchangé)."""
from analytics.cli import generate_report

CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,0:50,B,9,tir,but\n"
HOLE = {"kind": "period_start", "period": 1, "clock_after": 90, "score_before": [1, 0], "score_after": [1, 0],
        "assumed_length": 480, "sure": True}


def _html(sup):
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"),
                                   meta={"debut_video_suppose": sup, "trous_video": [HOLE]})
    assert not errors
    return html


def test_sure_start_period_not_entire():
    sup = {"period": 1, "clock": 90, "second": 0.0, "missing_play_s": 390, "period_length_s": 480, "assumed": True,
           "sure": True, "sure_missing_s": 90}
    html = _html(sup)
    assert "P1 codée seulement à partir de 1:30 (début de période non filmé) ; Début de P2" not in html
    assert "P1 codée seulement à partir de 1:30 (début de période non filmé) ; début de P2 → P2 1:30 non filmé" in html
    assert "comparent des périodes toutes incomplètes (aucune période codée n'est entière)" in html
    assert "comparent une période incomplète à des périodes entières" not in html


def test_maybe_start_unchanged():
    sup = {"period": 1, "clock": 300, "second": 0.0, "missing_play_s": 180, "period_length_s": 480, "assumed": True}
    html = _html(sup)
    assert "P1 codée seulement à partir de" not in html
    assert "comparent une période incomplète à des périodes entières" in html
