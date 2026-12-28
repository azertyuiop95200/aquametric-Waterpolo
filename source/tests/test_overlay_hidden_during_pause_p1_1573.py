"""P1-1573 : bandeau retiré (vidé) pendant une pause sur un quart des images échantillonnées.

Avant : la règle « contour fixe sur ≥ 80 % des images » ne voyait plus les bords du bandeau, la zone « haut large »
(0–72 %) était retenue et coupait le chrono (« Q1 1:3 ») → aucun chrono lu de toute la vidéo (sonde du passage 593).
"""
import cv2
import numpy as np

from services import vision_baseline as vb


def _frames(blank_from=30, n=40):
    frames = []
    for i in range(n):
        f = np.full((480, 854, 3), (168, 111, 30), np.uint8)
        cv2.rectangle(f, (0, 0), (853, 48), (0, 0, 0), -1)
        if i < blank_from:
            cv2.putText(f, "GRANVILLE 1 - 0 LILLE", (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            sec = 59 - i
            cv2.putText(f, f"Q1 0:{sec:02d}", (520, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        frames.append(f)
    return frames


def _right_edge_px(cands):
    c = cands[0]
    return (c.x + c.w) * 854


def _clock_right_px(frames):
    edges = cv2.Canny(cv2.cvtColor(frames[0][:48], cv2.COLOR_BGR2GRAY), 80, 180) > 0
    return int(np.nonzero(edges.any(axis=0))[0].max())


def test_zone_keeps_the_whole_clock_when_the_board_is_hidden_on_a_quarter_of_frames():
    frames = _frames()
    cands = vb._scoreboard_candidates(frames)
    assert _right_edge_px(cands) >= _clock_right_px(frames), cands


def test_without_the_filter_the_clock_was_cut(monkeypatch):
    frames = _frames()
    monkeypatch.setattr(vb, "_frames_with_overlay", lambda fr, zone: fr)
    cands = vb._scoreboard_candidates(frames)
    assert _right_edge_px(cands) < _clock_right_px(frames), cands


def test_board_always_shown_unchanged(monkeypatch):
    frames = _frames(blank_from=40)
    with_filter = vb._scoreboard_candidates(frames)
    monkeypatch.setattr(vb, "_frames_with_overlay", lambda fr, zone: fr)
    assert vb._scoreboard_candidates(frames) == with_filter
    assert _right_edge_px(with_filter) >= _clock_right_px(frames)


def test_board_hidden_on_most_frames_is_not_filtered():
    frames = _frames(blank_from=15)
    h, w = frames[0].shape[:2]
    assert vb._frames_with_overlay(frames, (0, 0, w, 96)) is frames
