"""P2-2580 / P3-2581 (sonde 698 : `sonde_deux_fichiers.py --trois --duree 7:00`) : « Q3.mp4 » commence exactement au
début de Q3 (Q3 lue 6:57 trois secondes après l'ouverture du fichier), Q2 lue pour la dernière fois à 4:30. Le diagnostic
disait « fin de Q2 et début de Q3 : … au moins 270 s de jeu absentes » alors que le début de Q3 tient dans la vidéo
écoulée : il dit « fin de Q2 » (comme `video_jump_between`). Le candidat disait « fin de Q2 absents de la vidéo ».
Les deux bouts réellement absents : inchangé (test P2-1261) ; Q2 lue jusqu'à 0:00 : « début de Q3 » (P2-1531)."""
from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import infer_candidates


def _row(second, period, clock, home, away):
    return {"second": float(second), "home_score": home, "away_score": away, "ocr_confidence": .9, "period": period,
            "clock_seconds": clock, "numbers": [home, away], "raw_text": f"GRA {home}-{away} LIL Q{period}",
            "is_replay": False, "is_break": False, "is_final": False, "roi_name": "top"}


def _rows(q3_first=417, home_after=1):
    rows = [_row(s, 2, 300 - s, 1, 0) for s in (0, 10, 20, 30)]  # Q2 lue jusqu'à 4:30
    return rows + [_row(33.2 + 10 * k, 3, q3_first - 10 * k, home_after, 0) for k in range(4)]


def test_only_end_of_period_named_when_next_start_fits_in_elapsed_video():
    d = analysis_diagnostics({"observations": _rows()}, [], period_s=420)
    [g] = d["unfilmed_gaps"]
    assert g["kind"] == "period_junction"
    assert g["label"].startswith("fin de Q2 : dernier chrono lu 4:30 à 30,0 s, puis Q3 lu 6:57 dès 33,2 s"), g["label"]
    assert "début de Q3" not in g["label"]


def test_both_ends_still_named_when_next_start_really_missing():
    d = analysis_diagnostics({"observations": _rows(q3_first=380)}, [], period_s=420)
    [g] = d["unfilmed_gaps"]
    assert g["label"].startswith("fin de Q2 et début de Q3 : dernier chrono lu 4:30"), g["label"]


def test_candidate_end_only_singular():
    cands = [c for c in infer_candidates(_rows(home_after=2), [], period_s=420)
             if c.evidence.get("time_precision") == "score_bracket_across_period_end"]
    assert cands and "fin de Q2 absente de la vidéo (périodes de 7:00)" in cands[0].summary, [c.summary for c in cands]
    assert "absents" not in cands[0].summary
