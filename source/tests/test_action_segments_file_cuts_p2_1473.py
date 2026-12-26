"""P2-1473 : vidéo importée en plusieurs fichiers assemblés (Q1a.mp4 600 s + Q1b.mp4) : l'analyse des actions découpait la
vidéo en séquences de 60 s sans tenir compte des jonctions ; une séquence à cheval (ex. 570–630 s si la jonction est à
600 s) montrait au moteur une coupure en plein extrait et une possession pouvait être mesurée à travers deux fichiers."""
import json

from services.video_action_runner import file_cuts, segment_plan, split_at_cuts
from services.video_parts import manifest_path


def test_sequences_coupees_a_la_jonction_contexte_dans_son_fichier():
    plan, _ = segment_plan(150.0)
    pieces = split_at_cuts(plan, [100.0])
    assert [(p["start"], p["end"]) for p in pieces] == [(0, 60), (60, 100), (100, 120), (120, 150)]
    assert [p["index"] for p in pieces] == [0, 1, 2, 3]
    assert pieces[1]["clip_end"] == 100 and pieces[2]["clip_start"] == 100  # contexte ± 2 s jamais dans l'autre fichier
    assert pieces[1]["clip_start"] == 58 and pieces[3]["clip_start"] == 118
    for p in pieces:
        assert p["capture_start"] == p["clip_start"] and abs(p["capture_duration"] - (p["clip_end"] - p["clip_start"])) < 1e-9
    # Jonction déjà sur une borne de séquence : seul le contexte est borné.
    pieces = split_at_cuts(plan, [60.0])
    assert [(p["start"], p["end"]) for p in pieces] == [(0, 60), (60, 120), (120, 150)]
    assert pieces[0]["clip_end"] == 60 and pieces[1]["clip_start"] == 60


def test_rien_de_change_sans_jonction_ou_pour_une_capture_acceleree():
    plan, _ = segment_plan(150.0)
    assert split_at_cuts(plan, []) == plan
    fast, _ = segment_plan(150.0, {"playback_rate": 2})
    assert split_at_cuts(fast, [100.0]) == fast


def test_jonctions_lues_dans_le_manifeste(tmp_path):
    video = tmp_path / "match.mp4"
    video.write_bytes(b"x")
    assert file_cuts(video) == []
    manifest_path(video).write_text(json.dumps({"file": video.name, "parts": [
        {"name": "Q1a.mp4", "offset": 0.0, "duration": 600.0}, {"name": "Q1b.mp4", "offset": 600.0, "duration": 640.0},
        {"name": "Q2.mp4", "offset": 1240.0, "duration": 500.0}]}), encoding="utf-8")
    assert file_cuts(video) == [600.0, 1240.0]
