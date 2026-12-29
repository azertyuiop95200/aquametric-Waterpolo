"""P2-1880 : vidéo (ou capture du lien YouTube) commencée à Q1 3:00, durée de période non réglée (sonde du passage 628 :
deux fichiers qui se recouvrent, Partie1.mp4 commençant à Q1 3:00). Le rapport d'analyse n'en disait rien (P2-1469 exige
une durée réglée) alors qu'il disait « Début de Q2 peut-être absent … si les périodes durent 8:00 » (P2-1524), et la page
Statistiques écrivait « temps de jeu en tête … (sur 7:40 de jeu filmé : vidéo arrêtée à P1 0:20) » alors que seules
2:40 sont filmées. Dit maintenant sous la même hypothèse, jamais affirmé ni compté comme morceau absent prouvé."""
from analytics import report
from services.analysis_diagnostics import analysis_diagnostics, assumed_video_start


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _from(clock0, n=40):
    return [_obs(s, 1, clock0 - s, 1 if s >= 60 else 0, 0) for s in range(0, n * 4, 4)]


def test_debut_de_q1_dit_sous_hypothese():
    d = analysis_diagnostics({"observations": _from(180)}, [], team_names=("Granville", "Lille"))
    assert ("Début de Q1 peut-être absent de la vidéo : première lecture du tableau Q1 3:00 à 0,0 s de la vidéo : "
            "5:00 de jeu non filmées si les périodes durent 8:00 (durée de période non réglée, supposée") in d["message"]
    assert d["assumed_video_start"]["assumed"] is True
    assert d["video_start_in_period"] is None  # jamais affirmé comme P2-1469
    assert not any(g.get("kind") == "period_start" for g in d["unfilmed_gaps"])


def test_rien_si_duree_reglee_ou_debut_filme():
    # durée réglée : P2-1469 l'affirme (« période réglée à »), pas l'hypothèse
    d = analysis_diagnostics({"observations": _from(180)}, [], period_s=480)
    assert d["assumed_video_start"] is None and "peut-être absent" not in d["message"]
    assert "période réglée à 8:00" in d["message"]
    # vidéo commencée à Q1 7:55 : dans la tolérance, rien
    assert assumed_video_start(_from(475, 20), None) is None
    assert "peut-être absent" not in analysis_diagnostics({"observations": _from(475, 20)}, [])["message"]


def _flow_S(**extra):
    S = {"noms": {"A": "Granville", "B": "Lille"},
         "deroule_score": {"changements_en_tete": 0, "egalisations": 1, "ecart_max": {"A": 1, "B": 0},
                           "temps": {"A": 45, "B": 0, "egalite": 415, "total": 460}, "fin_filmee": 460},
         "fin_video": {"period": 1, "clock": 20}}
    S.update(extra)
    return S


def test_page_statistiques_ne_dit_plus_jeu_filme():
    before = report.score_flow_html(_flow_S())
    assert "sur 7:40 de jeu filmé : vidéo arrêtée à P1 0:20" in before  # début filmé : inchangé
    html = report.score_flow_html(_flow_S(debut_video_suppose={"period": 1, "clock": 180, "second": 0.0}))
    assert "jeu filmé" not in html
    assert ("sur 7:40 de jeu : début de P1 peut-être non filmé (première lecture du tableau à P1 3:00, durée de "
            "période non réglée), vidéo arrêtée à P1 0:20, suite non filmée") in html
