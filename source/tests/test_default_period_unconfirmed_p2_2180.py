"""P2-2180 (sonde 658 `sonde_youtube_capture.py --duree 8 --parties 2 --lille-saut --xml …`) : durée de période réglée à
8:00 dans « Coder le match » (c'est aussi le sélecteur par défaut, P2-1262), mais aucun chrono lu au-delà de 7:00 ne la
confirme : le diagnostic l'écarte (``_explicit_period_s``) et l'en-tête de la page Statistiques disait « durée de période
non réglée (la régler dans « Coder le match » pour le mesurer) » — faux pour l'utilisatrice qui l'avait réglée, et la
régler de nouveau ne changeait rien. Dit maintenant « durée de période de 8:00 non confirmée … »."""
import re

from analytics.cli import generate_report
from services.analysis_diagnostics import analysis_diagnostics, capture_start_outside_link


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _from(clock0, n=40):
    return [_obs(s, 1, clock0 - s, 1 if s >= 60 else 0, 0) for s in range(0, n * 4, 4)]


def test_diagnostic_dit_reglage_par_defaut_non_confirme():
    d = analysis_diagnostics({"observations": _from(180)}, [], team_names=("Granville", "Lille"),
                             period_default_unconfirmed=True)
    assert ("5:00 de jeu non filmées si les périodes durent 8:00 (durée de période de 8:00 non confirmée : réglage par "
            "défaut de « Coder le match », aucun chrono lu au tableau au-delà de 7:00)") in d["message"], d["message"]
    assert "non réglée" not in d["message"]
    assert d["assumed_video_start"]["defaut_non_confirme"] is True
    # sans réglage enregistré : inchangé
    d = analysis_diagnostics({"observations": _from(180)}, [], team_names=("Granville", "Lille"))
    assert "(durée de période non réglée, supposée ; la régler dans « Coder le match » pour l’affirmer)" in d["message"]
    assert "defaut_non_confirme" not in d["assumed_video_start"]


def test_debut_de_periode_apres_saut_et_lien():
    obs = [_obs(s, 1, 90 - s, 0, 0) for s in range(0, 92, 4)] + [_obs(92 + s, 2, 300 - s, 0, 0) for s in range(0, 60, 4)]
    d = analysis_diagnostics({"observations": obs}, [], period_default_unconfirmed=True)
    assert "Début de Q2" in d["message"] and "8:00 non confirmée" in d["message"] and "non réglée" not in d["message"]
    start = {"period": 1, "clock": 90, "second": 30.0, "missing_play_s": 390, "period_length_s": 480, "assumed": True,
             "defaut_non_confirme": True, "capture_start": {"second": 30.0}}
    assert capture_start_outside_link(start)["defaut_non_confirme"] is True


def _header(meta):
    html, errors = generate_report("periode,chrono,equipe,joueur,type,issue\n1,2:00,A,4,tir,but\n1,1:00,B,9,tir,but\n",
                                   team_names=("Granville", "Lille"), meta=meta)
    assert not errors
    m = re.search(r'<p class="sub warn" id="debutVideoSuppose"[^>]*>(.*?)</p>', html)
    return (m.group(1).replace("&#x27;", "'").replace("&#39;", "'") if m else None), html


def test_page_statistiques_ne_dit_plus_non_reglee():
    sup = {"period": 1, "clock": 180, "second": 0.0, "missing_play_s": 300, "period_length_s": 480, "assumed": True,
           "defaut_non_confirme": True}
    txt, html = _header({"debut_video_suppose": sup})
    assert ("peut-être non filmé (5:00 de jeu si les périodes durent 8:00), durée de période de 8:00 non confirmée "
            "(réglage par défaut de « Coder le match », aucun chrono lu au tableau au-delà de 7:00) ;") in txt, txt
    assert "non réglée" not in html
    link = dict(sup, hors_lien=True, origin=30.0, first_clock=180, second=30.0)
    txt, html = _header({"debut_video_suppose": link})
    assert "durée de période de 8:00 non confirmée" in txt and "régler la durée" not in txt, txt
