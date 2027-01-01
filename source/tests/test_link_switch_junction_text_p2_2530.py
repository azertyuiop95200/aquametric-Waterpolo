"""P2-2530 (sonde 693 : `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --lille-saut`) : candidat vu entre la fin
du lien 1 et le début du lien 2 : « Q2 dès 1:30, 0,1 s de vidéo plus tard (saut de la vidéo) » — ce n'est pas un saut dans
une vidéo mais le passage d'un lien du match au suivant. Texte de la partie trop courte (P2-1900) : toujours réécrit."""
from services.youtube_parts import JUMP_TXT, _link_switch_txt, junction_candidates


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "is_replay": False, "is_break": False, "is_final": False}


BEFORE = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 6)] + [_obs(89.9, 1, 0, 1, 0)]
AFTER = [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 180, 6)]


def test_junction_summary_names_link_switch():
    cands = junction_candidates(BEFORE, AFTER, 90.0, (1, 2), [])
    texts = [c["summary"] for c in cands]
    assert texts, cands
    assert not any("saut de la vidéo" in t for t in texts), texts
    assert any("Q2 dès 1:30, 0,1 s plus tard dans la chronologie du match (passage de la vidéo 1 à la vidéo 2) : le début "
               "de Q2 n'est pas filmé" in t for t in texts), texts
    assert not any(JUMP_TXT in t for t in texts)


def test_short_part_rewrite_still_applies():
    from services.analysis_product import _mark_junctions_after_short_parts
    summary = "Mais Q1 est lue pour la dernière fois à 1:02 et Q2 dès 1:30, 0,1 s" + _link_switch_txt([1, 2]) + " suite."
    agg = {"automatic": {"candidates": [{"summary": summary, "evidence": {"across_parts": [1, 2]}}]}}
    _mark_junctions_after_short_parts(agg, [{"part": 1, "offset_s": 0, "captured_s": 62, "duration_s": 90}])
    out = agg["automatic"]["candidates"][0]["summary"]
    assert "dont la fin de la partie 1 du lien pas encore capturée :" in out and "passage de la vidéo" not in out
