"""P3-1680 : but codé avec un instant vidéo au saut de la vidéo (fin de P1 lue puis P2 déjà à 5:56) et un chrono dans le
passage absent (P3-1670, sonde 607 `--sup-trou`) : le lien « ▶ » de la liste des buts et de la chronologie de la page
résultat menait sans réserve à un instant qui ne montre pas ce but. C'est dit sous le lien, jamais corrigé."""
from types import SimpleNamespace

from analytics.cli import generate_report

CSV = ("video_s,periode,chrono,equipe,joueur,type,issue\n"
       "30,1,1:00,A,4,tir,but\n91,2,7:55,A,4,tir,but\n130,2,5:20,B,9,tir,but\n")
NOTE = "instant vidéo au saut de la vidéo (tableau lu P1 0:00 à 89,9 s puis P2 5:56 à 93,2 s)"


def _obs():
    out = [{"second": 80.9 + k, "period": 1, "clock_seconds": 9 - k, "home_score": 1, "away_score": 0,
            "ocr_confidence": .9} for k in range(10)]
    out += [{"second": 93.2 + k, "period": 2, "clock_seconds": 356 - k, "home_score": 2, "away_score": 0,
             "ocr_confidence": .9} for k in range(12)]
    return out


def test_liste_des_buts_dit_le_saut():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert not errors
    assert html.count(NOTE) == 1
    assert "chrono codé dans le passage absent, ce but ne se voit pas à cet instant, à vérifier" in html


def test_rien_si_le_chrono_est_atteignable():
    html, _ = generate_report(CSV.replace("91,2,7:55", "91,2,5:58"), team_names=("Granville", "Lille"),
                              meta={"observations_tableau": _obs()})
    assert "saut de la vidéo (tableau lu" not in html


def test_chronologie_de_la_page_resultat(monkeypatch):
    import match_stats_routes
    from analysis_result_clean_v2 import _mark_off_video
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: _obs())
    monkeypatch.setattr(match_stats_routes, "_period_length_set", lambda db, match_id, observations=None: False)
    summary = {"timeline": [{"periode": 2, "chrono": "07:55", "equipe": "A", "video_s": 91.0},
                            {"periode": 2, "chrono": "05:20", "equipe": "B", "video_s": 130.0}]}
    _mark_off_video(None, SimpleNamespace(id=1), SimpleNamespace(csv_text=CSV), summary, {}, None, None)
    assert summary["timeline"][0]["hors_video_saut"] == "tableau lu P1 0:00 à 89,9 s puis P2 5:56 à 93,2 s"
    assert "hors_video_saut" not in summary["timeline"][1] and "hors_video" not in summary["timeline"][1]
