"""P1-339 : une période absente de la vidéo est écrite en tête du rapport (bandeau « Résultats partiels »)."""
from services.analysis_diagnostics import analysis_diagnostics, missing_periods


def _change(second, before, after, skipped=()):
    return {"second": second, "event_type": "period_change_candidate",
            "evidence": {"before_period": before, "after_period": after, "skipped_periods": list(skipped)}}


def test_periode_sautee_entre_deux_fichiers_dans_le_message():
    auto = {"observations": [{"second": 1}], "candidates": [_change(480, 1, 3, [2])], "summary": {}}
    diag = analysis_diagnostics(auto, [])
    assert diag["missing_periods"] == [2]
    assert "Période Q2 absente de la vidéo" in diag["message"]


def test_video_commencee_en_q3_et_q4_sautee_plus_tard():
    cands = [_change(900, 3, 6, [4, 5]), {"second": 10, "event_type": "goal_candidate_home", "evidence": {}}]
    assert missing_periods(cands) == [1, 2, 4, 5]
    msg = analysis_diagnostics({"observations": [{}], "candidates": cands, "summary": {}}, [])["message"]
    assert "Périodes Q1, Q2, Q4, Q5 absentes" in msg


def test_match_complet_sans_mention():
    cands = [_change(480, 1, 2), _change(960, 2, 3), _change(1440, 3, 4)]
    diag = analysis_diagnostics({"observations": [{}], "candidates": cands, "summary": {}}, [])
    assert diag["missing_periods"] == []
    assert "absente" not in diag["message"]


def test_preuve_illisible_ignoree():
    assert missing_periods([{"event_type": "period_change_candidate", "evidence": {"before_period": "x"}}]) == []
