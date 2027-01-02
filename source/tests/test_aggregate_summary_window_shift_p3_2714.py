"""P3-2714 (sonde 711) : candidat d'une partie YouTube recalé sur la chronologie du match dont le résumé gardait la fenêtre du
bandeau dans la vidéo de la partie (« entre 38,5 s et 41,7 s » sous « instant dans la chronologie du match », ▶ 02:11)."""
from services.youtube_parts import _shift

CAND = {"second": 41.7, "event_type": "goal_candidate_away",
        "summary": "Bandeau confirmé 1-0 → 1-1 entre 38,5 s et 41,7 s. Le but est compté depuis le changement du bandeau.",
        "evidence": {"bracket_start_second": 38.5, "bracket_end_second": 41.7}}


def test_window_in_summary_shifted_like_evidence():
    out = _shift(CAND, 90.0, 2)
    assert out["evidence"]["bracket_start_second"] == 128.5 and out["second"] == 131.7
    assert out["summary"].startswith("Bandeau confirmé 1-0 → 1-1 entre 128,5 s et 131,7 s."), out["summary"]
    assert CAND["summary"].startswith("Bandeau confirmé 1-0 → 1-1 entre 38,5 s")  # original intact


def test_untouched_without_offset_or_matching_text():
    assert _shift(CAND, 0.0, 1)["summary"] == CAND["summary"]
    other = dict(CAND, summary="Changement de période au tableau d'affichage : Q1 → Q2.")
    assert _shift(other, 90.0, 2)["summary"] == other["summary"]
