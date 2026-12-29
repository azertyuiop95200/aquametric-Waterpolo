"""P3-1960 (sonde 636, `sonde_youtube_capture.py --recapture courte-avant --xml --xml-decalage 30 --vitesse 1 --feuilles
mt-juste`) : capture du lien commencée à Q1 1:30, durée de période non réglée : le rapport disait « Début de Q1 peut-être
absent de la vidéo » et la page Statistiques « début de P1 peut-être non filmé », alors qu'aucune période ne dure 1:30 :
le début manque forcément, seule la quantité (6:30 si 8:00) est supposée. Q1 3:00 (période de 3:00 possible à la
tolérance près) : « peut-être » inchangé (test_assumed_video_start_p2_1880)."""
from analytics import report
from services.analysis_diagnostics import analysis_diagnostics, assumed_video_start


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _from(clock0, n=20):
    return [_obs(s, 1, clock0 - s, 1 if s >= 30 else 0, 0) for s in range(0, n * 4, 4) if clock0 - s >= 0]


def test_debut_de_q1_affirme_quand_le_chrono_est_trop_court():
    d = analysis_diagnostics({"observations": _from(90)}, [], team_names=("Granville", "Lille"))
    assert ("Début de Q1 absent de la vidéo : première lecture du tableau Q1 1:30 à 0,0 s de la vidéo, alors qu'une "
            "période dure au moins 3:00 : au moins 1:30 de jeu non filmées, 6:30 si les périodes durent 8:00 (durée de "
            "période non réglée, supposée ; la régler dans « Coder le match » pour mesurer ce manque)") in d["message"]
    assert "peut-être absent" not in d["message"]
    s = d["assumed_video_start"]
    assert s["assumed"] is True and s["sure"] is True and s["sure_missing_s"] == 90
    assert d["video_start_in_period"] is None  # quantité toujours supposée : pas un morceau absent mesuré
    assert not any(g.get("kind") == "period_start" for g in d["unfilmed_gaps"])


def test_seuil_et_temps_de_video_ecoule():
    assert assumed_video_start(_from(180), None).get("sure") is None  # Q1 3:00 : période de 3:00 possible
    assert assumed_video_start(_from(160), None)["sure"] is True  # 2:40 + 20 s de tolérance = 3:00
    # première lecture Q1 2:30 à 20 s de vidéo : le début de Q1 a pu être filmé pendant ces 20 s (période de 3:00 ou moins)
    late = [o for o in _from(170) if o["second"] >= 20]
    assert late[0]["clock_seconds"] == 150 and assumed_video_start(late, None).get("sure") is None


def test_page_statistiques_dit_non_filme():
    S = {"noms": {"A": "Granville", "B": "Lille"},
         "deroule_score": {"changements_en_tete": 0, "egalisations": 1, "ecart_max": {"A": 1, "B": 0},
                           "temps": {"A": 30, "B": 0, "egalite": 450, "total": 480}, "fin_filmee": 480},
         "debut_video_suppose": {"period": 1, "clock": 90, "second": 0.0, "sure": True}}
    html = report.score_flow_html(S)
    assert "début de P1 non filmé (première lecture du tableau à P1 1:30, durée de période non réglée)" in html
    assert "peut-être" not in html
