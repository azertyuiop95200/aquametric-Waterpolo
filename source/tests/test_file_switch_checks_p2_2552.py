"""P2-2552 / P2-2553 : vidéo assemblée de deux fichiers importés (« Q1.mp4 », « Q2.mp4 ») : contrôles des buts codés avec
le tableau (« entre 89,9 s et 93,1 s de vidéo, à un saut de la vidéo ») et texte des candidats / extraits (« 3,2 s de
vidéo plus tard (saut de la vidéo) ») : c'est le passage du fichier 1 au fichier 2 (sonde 695,
`sonde_deux_fichiers.py --lille-goal-unfilmed`)."""
from types import SimpleNamespace

from analytics.scoreboard_clock import _jump_name, file_switch_parts
from match_stats_routes import _tag_file_parts

PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Q2.mp4", "offset": 90.0, "duration": 90.0}]
JUMP = " de vidéo plus tard (saut de la vidéo) :"


def _rows():
    return [{"second": 80.0, "period": 1, "clock_seconds": 10}, {"second": 89.9, "period": 1, "clock_seconds": 0},
            {"second": 93.1, "period": 2, "clock_seconds": 356}, {"second": 100.0, "period": 2, "clock_seconds": 349}]


def test_readings_tagged_and_jump_named():
    tagged = _tag_file_parts(_rows(), PARTS)
    assert [r.get("fichier") for r in tagged] == [1, 1, 2, 2] and tagged[2]["fichier_nom"] == "Q2.mp4"
    assert "fichier" not in _rows()[0]  # copies
    assert file_switch_parts(tagged, 89.9, 93.1) == (1, 2, "Q2.mp4")
    assert _jump_name(tagged, 89.9, 93.1) == ("au passage du fichier 1 au fichier 2 « Q2.mp4 » (vidéo assemblée)",
                                              "ce passage")
    # Fenêtre dans un même fichier, ou vidéo d'un seul fichier : inchangé.
    assert file_switch_parts(tagged, 80.0, 89.9) is None
    single = _tag_file_parts(_rows(), PARTS[:1])
    assert "fichier" not in single[0]
    assert _jump_name(single, 89.9, 93.1) == ("à un saut de la vidéo", "le saut")


def test_candidate_and_clip_text_named(monkeypatch):
    import analysis_result_clean_v2 as page
    from services import analysis_product
    rows = [{"second": 89.9, "end_second": 93.1, "summary": "Q2 dès 5:56, 3,2 s" + JUMP + " si …",
             "note": "3,2 s" + JUMP + " x"}]
    out = page._with_video_part(rows, PARTS)[0]
    assert "(passage du fichier 1 au fichier 2 « Q2.mp4 ») :" in out["summary"] and "saut" not in out["note"]
    assert out["video_part"]["spans_to"] == 2
    inside = page._with_video_part([dict(rows[0], end_second=89.95)], PARTS)[0]
    assert "saut de la vidéo" in inside["summary"]
    # Snapshot (page résultat, rapport) : candidat dont la fenêtre enjambe le début du fichier 2.
    monkeypatch.setattr(analysis_product, "_uploaded_file_parts", lambda match: PARTS)
    snap = {"automatic": {"candidates": [
        {"summary": "3,2 s" + JUMP, "evidence": {"bracket_start_second": 89.9, "bracket_end_second": 93.1}},
        {"summary": "3,2 s" + JUMP, "evidence": {"bracket_start_second": 20.0, "bracket_end_second": 23.0}}]}}
    analysis_product._name_file_switch_jumps(SimpleNamespace(), snap)
    c1, c2 = snap["automatic"]["candidates"]
    assert c1["summary"] == "3,2 s de vidéo plus tard (passage du fichier 1 au fichier 2 « Q2.mp4 ») :"
    assert c2["summary"] == "3,2 s" + JUMP
