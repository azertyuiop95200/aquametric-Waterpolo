"""P1-2250 (sonde 665 `sonde_youtube_capture.py --parties 2 --lien-doublon --recapture courte-apres --recapture-partie 1`) :
partie 1 du lien capturée seulement sur 0:28 (sur 1:30), partie 2 qui remontre toute la vidéo 1. Tout le début de la vidéo 2
(90 s) passait pour un passage revu : ses lectures nouvelles (but de Granville lu 1–0 après 0:28 de jeu) étaient ignorées,
« dernier score relu 0–0 à 27,8 s », but codé « pas relu au tableau »."""
from analytics.scoreboard_clock import board_goals_messages
from services.analysis_diagnostics import youtube_overlaps_note
from services.youtube_parts import aggregate_captures
from tests.test_goals_across_video_parts_p1_865 import _capture
from tests.test_youtube_parts_overlap_p1_1544 import NAMES, _readings

GOAL = [{"type": "tir", "issue": "but", "situation": "jeu_place", "equipe": "A", "periode": 1, "chrono": 120,
         "video_s": 150.0}]  # codé à l'instant de la vidéo 2 (60 s de jeu, jamais capturé dans la vidéo 1)


def _auto(first_end):
    # vidéo 1 (lien de 90 s) capturée de 0 à ``first_end`` s ; vidéo 2 placée à 90 s : reprend au même instant de jeu (0 s)
    return aggregate_captures([_capture(1, 0.0, _readings(0, first_end, 4)),
                               _capture(2, 90.0, _readings(0, 90, 4))], 2)["automatic"]


def test_only_captured_part_of_previous_video_is_refilmed():
    auto = _auto(28)
    win = auto["overlap_windows"][0]
    assert win["seconds"] >= 87 and win.get("from_start") is True  # la vidéo 2 reprend dès le début du lien 1
    assert 24 <= win["refilmed_seconds"] <= 30 and win["shift"] == win["seconds"]
    refilmed = [r for r in auto["observations"] if r.get("replay_reason") == "refilmed_overlap"]
    assert refilmed and all(90 <= r["second"] < 120 for r in refilmed)
    new = [r for r in auto["observations"] if r["second"] >= 120]
    assert new and not any(r.get("is_replay") for r in new)
    assert max(r["home_score"] for r in new) == 1  # le but de Granville (60 s de jeu) reste lu
    assert any("seules les 0:2" in str(x) and "la suite de la vidéo 2 est nouvelle" in str(x) for x in auto["limitations"])
    assert "la suite de la vidéo 2 est nouvelle" in youtube_overlaps_note(auto["overlap_windows"])
    # le but codé dans la partie nouvelle de la vidéo 2 est relu au tableau : rien à signaler
    assert board_goals_messages(GOAL, auto["observations"], NAMES, placed_goals=True) == []


def test_previous_video_fully_captured_unchanged():
    auto = _auto(90)
    win = auto["overlap_windows"][0]
    assert "refilmed_seconds" not in win and "shift" not in win
    assert all(r.get("is_replay") for r in auto["observations"] if 90 <= r["second"] < 178)
    assert "la suite de la vidéo" not in youtube_overlaps_note(auto["overlap_windows"])
