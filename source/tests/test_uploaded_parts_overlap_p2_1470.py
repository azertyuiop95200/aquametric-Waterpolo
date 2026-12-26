"""P2-1470 : fichiers vidéo importés ensemble qui se recouvrent (le 2e reprend avant la fin du 1er).

Sonde du passage 547 : lectures du tableau d'une vidéo assemblée Q1a.mp4 (600 s) + Q1b.mp4 qui reprend 40 s / 90 s avant la
fin de Q1a. Les buts n'étaient comptés qu'une fois (justes), mais rien ne disait que ce passage était filmé deux fois :
la mesure par le chrono (P1-1043) n'était faite que pour les liens YouTube."""
import json
from types import SimpleNamespace

from services.analysis_diagnostics import overlaps_note, uploaded_parts_overlaps
from services.autonomous_engine import infer_candidates

GOALS = [(100, "g"), (400, "d"), (580, "g"), (900, "g")]  # instants de match (secondes écoulées, périodes de 8 min)


def _obs(match_t, video_t):
    left = sum(1 for g, s in GOALS if s == "g" and g <= match_t)
    right = sum(1 for g, s in GOALS if s == "d" and g <= match_t)
    return {"second": float(video_t), "home_score": left, "away_score": right, "ocr_confidence": .9,
            "period": 1 + int(match_t // 480), "clock_seconds": 480 - (match_t % 480),
            "raw_text": f"ROUEN {left} - {right} NICE"}


def _assembled(lap):
    rows = [_obs(t, t) for t in range(2, 600, 6)]
    rows += [_obs(t, 600 + (t - (600 - lap))) for t in range(600 - lap + 2, 1200, 6)]
    return rows


PARTS = [{"index": 1, "name": "Q1a.mp4", "offset": 0.0, "duration": 600.0},
         {"index": 2, "name": "Q1b.mp4", "offset": 600.0, "duration": 640.0}]


def test_recouvrement_mesure_et_dit_buts_comptes_une_fois():
    for lap in (40, 90):
        rows = _assembled(lap)
        goals = [c for c in infer_candidates(rows, []) if c.event_type.startswith("goal_candidate_")]
        assert len(goals) == 4  # déjà juste avant ce correctif
        found = uploaded_parts_overlaps(rows, PARTS)
        assert len(found) == 1 and found[0]["parts"] == [1, 2] and abs(found[0]["seconds"] - lap) <= 1
        note = overlaps_note(found)
        assert "Fichiers vidéo qui se recouvrent" in note and "fichier 2 (Q1b.mp4)" in note and "fichier 1 (Q1a.mp4)" in note
        assert ("40 s" in note) if lap == 40 else ("1 min 30 s" in note)


def test_fichiers_qui_se_suivent_ou_fichier_unique_rien_dit():
    rows = [_obs(t, t) for t in range(2, 1200, 6)]
    assert uploaded_parts_overlaps(rows, PARTS) == []
    assert uploaded_parts_overlaps(_assembled(40), PARTS[:1]) == []
    assert uploaded_parts_overlaps(_assembled(40), []) == []
    assert overlaps_note([]) == ""
    # Sans chrono lu (tableau de score seul) : rien n'est affirmé.
    no_clock = [dict(r, clock_seconds=None) for r in _assembled(40)]
    assert uploaded_parts_overlaps(no_clock, PARTS) == []


def test_diagnostic_de_la_page_resultat(tmp_path, monkeypatch):
    import analysis_product_routes
    from services import analysis_product
    from services.video_parts import manifest_path
    monkeypatch.setattr(analysis_product_routes, "UPLOAD_DIR", tmp_path)
    video = tmp_path / "match_1.mp4"
    video.write_bytes(b"x")
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": PARTS}), encoding="utf-8")
    match = SimpleNamespace(id=1, video_source="upload", video_path=f"uploads/{video.name}")
    snapshot = {"automatic": {"observations": _assembled(40)}, "diagnostics": {"message": "Résultats partiels."}}
    analysis_product._note_uploaded_overlaps(match, snapshot)
    assert snapshot["diagnostics"]["message"].startswith("Résultats partiels. Fichiers vidéo qui se recouvrent")
    assert snapshot["diagnostics"]["uploaded_overlaps"][0]["parts"] == [1, 2]
    # Analyse périmée (vidéo changée depuis) : rien d'ajouté.
    stale = {"automatic": {"observations": _assembled(40), "stale_source": True}, "diagnostics": {"message": "x"}}
    analysis_product._note_uploaded_overlaps(match, stale)
    assert stale["diagnostics"] == {"message": "x"}
    # Lien YouTube : traité par ``aggregate_captures`` (P1-1043), pas ici.
    yt = {"automatic": {"observations": _assembled(40)}, "diagnostics": {"message": "x"}}
    analysis_product._note_uploaded_overlaps(SimpleNamespace(id=2, video_source="youtube", video_path=""), yt)
    assert yt["diagnostics"] == {"message": "x"}
