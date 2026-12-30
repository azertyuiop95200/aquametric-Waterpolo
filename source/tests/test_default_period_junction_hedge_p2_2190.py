"""P2-2190 (sonde 659 `sonde_deux_fichiers.py --duree 8:00 --q2-fige 20 --q2-start 300 --feuilles juste --tableaux
ecart`) : durée 4 × 8:00 enregistrée (sélecteur par défaut de « Coder le match », P2-1262) qu'aucun chrono lu au-delà de
7:00 ne confirme ; Q2.mp4 commence à Q2 5:00. La page résultat disait « Début de Q2 peut-être absent … 3:00 de jeu non
filmées si les périodes durent 8:00 (durée de période de 8:00 non confirmée …) », mais la page Statistiques affirmait
« Morceau du match absent de la vidéo : début de P2 → P2 5:00 (3:00 de jeu) » et le déroulé « dont 3:00 non filmées »
sans réserve (``duree_periode_reglee`` vrai dès qu'une ligne de réglage existe)."""
from types import SimpleNamespace

from analytics.cli import generate_report
from match_stats_routes import _period_length_set


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


OBS = [_obs(s, 1, 90 - s, 1 if s >= 30 else 0, 0) for s in range(0, 92, 4)] + \
      [_obs(92 + s, 2, 300 - s, 1, 0) for s in range(0, 80, 4)]


class _DB:
    def __init__(self, row):
        self.row = row

    def scalar(self, _query):
        return self.row


def test_reglage_par_defaut_non_confirme_est_suppose():
    row = SimpleNamespace(period_s=480, overtime_s=0)
    assert _period_length_set(_DB(row), 1, OBS) is False
    # confirmé par une lecture au-delà de 7:00 : réglé
    seen = OBS + [_obs(300 + s, 3, 470 - s, 1, 0) for s in range(0, 12, 4)]
    assert _period_length_set(_DB(row), 1, seen) is True
    # autre durée, ou sans lectures du tableau : réglée (inchangé)
    assert _period_length_set(_DB(SimpleNamespace(period_s=420, overtime_s=0)), 1, OBS) is True
    assert _period_length_set(_DB(row), 1) is True
    assert _period_length_set(_DB(None), 1, OBS) is False


def _report(length_set):
    csv = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,4:40,B,9,tir,but\n"
    html, errors = generate_report(csv, team_names=("Granville", "Lille"),
                                   meta={"observations_tableau": OBS, "duree_periode_reglee": length_set})
    assert not errors
    return html.replace("&#x27;", "'")


def test_page_statistiques_reserve_l_hypothese():
    html = _report(False)
    assert "début de P2 (si les périodes durent 8:00) → P2 5:00" in html, html
    html = _report(True)
    assert "début de P2 → P2 5:00" in html and "(si les périodes durent 8:00)" not in html
