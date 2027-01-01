"""P2-2582 (sonde 698 : `sonde_youtube_capture.py --parties 2 --lille-saut --duree 7:00`) : match YouTube en 2 liens,
durée de période réglée, lien 2 capturé dès Q2 1:30. La liste des morceaux absents du diagnostic disait « début de Q2 :
dernier chrono lu 0:00 à 89,9 s, puis Q2 lu 1:30 dès 90,0 s de la vidéo » (il n'y a pas une vidéo : chronologie du
match) sans dire que c'est le passage d'un lien au suivant. Vidéo importée seule : inchangé."""
from services.analysis_diagnostics import analysis_diagnostics, link_switch_between


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _auto(parts=True):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.9, 1, 0, 1, 0)]
    q2 = [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 180, 4)] + [_obs(179.9, 2, 0, 1, 1)]
    auto = {"observations": q1 + q2}
    if parts:
        auto["summary"] = {"capture_parts": [{"part": 1, "offset_s": 0.0, "summary": {}},
                                             {"part": 2, "offset_s": 90.0, "summary": {}}]}
    return auto


def test_gap_label_uses_match_chronology_and_link_switch():
    d = analysis_diagnostics(_auto(), [], period_s=420, team_names=("Granville", "Lille"))
    [g] = d["unfilmed_gaps"]
    assert g["label"].startswith("début de Q2 : dernier chrono lu 0:00 à 89,9 s, puis Q2 lu 1:30 dès 90,0 s de la "
                                 "chronologie du match (période réglée à 7:00 ; au passage de la vidéo 1 à la vidéo 2 "
                                 "(lien suivant du match), qui commence à 90,0 s de la chronologie du match)"), g["label"]
    assert "de la vidéo (" not in g["label"] and g["link_switch"]["to"] == 2


def test_single_video_unchanged():
    d = analysis_diagnostics(_auto(parts=False), [], period_s=420, team_names=("Granville", "Lille"))
    [g] = d["unfilmed_gaps"]
    assert "dès 90,0 s de la vidéo (période réglée à 7:00)" in g["label"] and "link_switch" not in g


def test_link_switch_between():
    parts = [(1, 0.0), (2, 90.0)]
    assert link_switch_between(89.9, 90.0, parts)["from"] == 1
    assert link_switch_between(10.0, 20.0, parts) is None and link_switch_between(89.9, 90.0, [(1, 0.0)]) is None


def test_stats_report_gap_names_link_switch():
    """P2-2584 : rapport statistique (« Morceau du match absent des vidéos du match : début de P2 → P2 1:30 ») : le passage
    d'un lien au suivant est dit, comme celui d'un fichier importé (P2-2550)."""
    from analytics.cli import filmed_gaps
    from analytics.report import _gap_span, _gap_state_txt
    d = analysis_diagnostics(_auto(), [], period_s=420, team_names=("Granville", "Lille"))
    gaps = filmed_gaps(d["unfilmed_gaps"], [{"periode": 1}, {"periode": 2}], 420)
    assert len(gaps) == 1 and gaps[0]["passage_fichiers"]["link"] is True
    assert _gap_span(gaps[0]) == "début de P2 → P2 1:30, au passage de la vidéo 1 à la vidéo 2 (lien suivant du match)"
    assert _gap_state_txt(gaps[0], "non codé").startswith(
        "début de P2 → P2 1:30 non filmé, au passage de la vidéo 1 à la vidéo 2 (lien suivant du match) (")
    single = analysis_diagnostics(_auto(parts=False), [], period_s=420, team_names=("Granville", "Lille"))
    assert "passage" not in _gap_span(filmed_gaps(single["unfilmed_gaps"], [{"periode": 1}, {"periode": 2}], 420)[0])
