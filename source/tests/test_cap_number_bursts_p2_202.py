"""P2-202 : lecture des numéros de bonnet — sur un match entier, les images sont lues par paires rapprochées.

Avant : 56 images régulières sur 20 min = une toutes les ~21 s, au-delà de la fenêtre de continuité (8 s) ;
aucune lecture répétée possible, donc jamais aucun numéro retenu, quelle que soit la qualité de la vidéo.
"""
import cv2
import numpy as np

import services.cap_number_vision as cnv


def _video(path, seconds, fps=1):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (160, 120))
    frame = np.full((120, 160, 3), (160, 110, 30), np.uint8)
    for _ in range(int(seconds * fps)):
        out.write(frame)
    out.release()


def test_full_match_sampling_reads_repeated_pairs(tmp_path, monkeypatch):
    video = tmp_path / "match.avi"
    _video(video, 1200)
    seconds = []

    def fake_detect(frame, second, **_):
        seconds.append(second)
        return [cnv.CapNumberObservation(second=second, number=7, confidence=0.9, x=0.4, y=0.4, w=0.02, h=0.03,
                                         color_hint="white")]

    monkeypatch.setattr(cnv, "tesseract_available", lambda: True)
    monkeypatch.setattr(cnv, "detect_cap_numbers_in_frame", fake_detect)
    tracks = cnv.sample_cap_numbers(video, 1200.0, max_samples=56)
    assert len(seconds) <= 56
    gaps = np.diff(sorted(seconds))
    assert min(gaps) <= 8.0  # au moins une paire dans la fenêtre de continuité
    assert tracks, "un numéro lu de façon répétée doit pouvoir être retenu"
    # toujours un indice visuel, jamais une identité
    assert all(t["identity_status"] == "player_indeterminate" for t in tracks)
    assert all(t["observations"] >= 2 for t in tracks)


def test_single_isolated_readings_are_still_rejected(tmp_path, monkeypatch):
    video = tmp_path / "match.avi"
    _video(video, 1200)
    calls = {"n": 0}

    def fake_detect(frame, second, **_):
        calls["n"] += 1
        # numéro différent à chaque image : aucune lecture répétée → rien n'est retenu
        return [cnv.CapNumberObservation(second=second, number=1 + calls["n"] % 13, confidence=0.9, x=0.4, y=0.4,
                                         w=0.02, h=0.03, color_hint="white")]

    monkeypatch.setattr(cnv, "tesseract_available", lambda: True)
    monkeypatch.setattr(cnv, "detect_cap_numbers_in_frame", fake_detect)
    assert cnv.sample_cap_numbers(video, 1200.0, max_samples=56) == []
