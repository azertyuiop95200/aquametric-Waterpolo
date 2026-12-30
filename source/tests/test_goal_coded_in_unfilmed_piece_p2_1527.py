"""P2-1527 : but codé avec un instant vidéo mais au chrono situé dans un morceau absent de la vidéo (2ᵉ fichier commencé
à Q2 6:00, but de Lille codé à Q2 7:10 et à 91 s de vidéo ; sonde du passage 570). Le lien « ▶ » de la liste des buts
ouvrait un instant où ce but ne se voit pas, sans réserve. C'est dit maintenant."""
from analytics.cli import generate_report

CSV = ("video_s,periode,chrono,equipe,joueur,type,issue\n"
       "30,1,1:00,A,4,tir,but\n91,2,7:10,B,7,tir,but\n160,2,4:50,A,9,tir,but\n")
START = {"period": 1, "clock": 90, "second": 0.0}
END = {"period": 2, "clock": 270, "second": 179.0, "later_periods": [3, 4]}


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


def _two_files(q2_start=360):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89, 1, 0, 1, 0)]
    q2 = [_obs(s, 2, q2_start - (s - 91), 1 if s < 159 else 2, 1) for s in range(91, 180, 4)]
    return q1 + q2


def test_lien_du_but_code_dans_le_morceau_non_filme_signale():
    meta = {"debut_video": START, "fin_video": END, "observations_tableau": _two_files()}
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta)
    assert not errors
    assert html.count('class="sub horsVideo"') == 1
    assert ("chrono codé dans un morceau absent de la vidéo (début de P2 (si les périodes durent 8:00) → P2 6:00) : ce "
            "but ne se voit pas à cet instant, à vérifier") in html


def test_rien_sans_morceau_non_filme():
    csv = CSV.replace("91,2,7:10", "95,2,5:56")
    meta = {"debut_video": START, "fin_video": END, "observations_tableau": _two_files(q2_start=480)}
    html, _ = generate_report(csv.replace("160,2,4:50", "160,2,6:50"), team_names=("Granville", "Lille"), meta=meta)
    assert "horsVideo" not in html


def test_chronologie_codee_de_la_page_resultat(monkeypatch):
    import match_stats_routes
    from types import SimpleNamespace
    from analysis_result_clean_v2 import _mark_off_video
    monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: _two_files())
    monkeypatch.setattr(match_stats_routes, "_period_length_set", lambda db, match_id, observations=None: False)
    summary = {"timeline": [{"periode": 2, "chrono": "07:10", "equipe": "B", "video_s": 91.0},
                            {"periode": 2, "chrono": "04:50", "equipe": "A", "video_s": 160.0}]}
    _mark_off_video(None, SimpleNamespace(id=1), SimpleNamespace(csv_text=CSV), summary, {}, None, None)
    assert summary["timeline"][0]["hors_video"] == "début de P2 (si les périodes durent 8:00) → P2 6:00"
    assert "hors_video" not in summary["timeline"][1]
