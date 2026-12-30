"""P3-2192 (sonde 659 `sonde_deux_fichiers.py --duree 8:00 --q2-fige 20 --q2-start 300 …`) : vidéo commencée à P1 1:30,
durée de période non réglée (ou 8:00 par défaut non confirmé), mais Q2 lue à 5:00 plus loin : le diagnostic borne le
début de P1 manquant par ce chrono (« au moins 3:24 de jeu ») ; l'en-tête de la page Statistiques ne donnait que cette
borne, sans la quantité sous l'hypothèse de 8:00 que la page donne partout ailleurs."""
import re

from analytics.cli import generate_report
from services.analysis_diagnostics import analysis_diagnostics


def _o(s, p, c, h, a):
    return {"second": float(s), "period": p, "clock_seconds": c, "home_score": h, "away_score": a,
            "ocr_confidence": .9, "roi_name": "top"}


OBS = [_o(2 + s, 1, 90 - s, 1 if s >= 30 else 0, 0) for s in range(0, 92, 4)] + \
      [_o(94 + s, 2, 300 - s, 1, 0) for s in range(0, 80, 4)]
CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,4:40,B,9,tir,but\n"


def _header(start):
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"debut_video": start})
    assert not errors
    m = re.search(r'id="debutVideo"[^>]*>(.*?)</p>', html)
    return m.group(1).replace("&#x27;", "'")


def test_quantite_supposee_ajoutee_a_la_borne():
    d = analysis_diagnostics({"observations": OBS}, [], team_names=("Granville", "Lille"), period_default_unconfirmed=True)
    start = d["video_start_in_period"]
    assert start["period_floor"]["period"] == 2 and start["missing_if_default_s"] == 388.0
    assert ("début de P1 non filmé (au moins 3:24 de jeu, 6:28 si les périodes durent 8:00 : durée de période de 8:00 "
            "non confirmée) ;") in _header(start)
    d = analysis_diagnostics({"observations": OBS}, [], team_names=("Granville", "Lille"))
    assert "6:28 si les périodes durent 8:00 : durée de période non réglée)" in _header(d["video_start_in_period"])


def test_duree_reglee_inchangee():
    d = analysis_diagnostics({"observations": OBS}, [], team_names=("Granville", "Lille"), period_s=420)
    start = d["video_start_in_period"]
    assert "missing_if_default_s" not in start
    assert "si les périodes durent" not in _header(start)
