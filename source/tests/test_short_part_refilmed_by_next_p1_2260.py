"""P1-2260 (lacune 665, sonde `sonde_youtube_capture.py --parties 2 --lien-doublon --recapture courte-apres
--recapture-partie 1`) : partie 1 du lien capturée seulement sur 0:28 (sur 1:30), partie 2 qui remontre toute la vidéo 1.
Le diagnostic disait « de 0:28 à 1:30 … pas encore mesuré … recapturer la partie 1 en entier ; aucune action de ce passage
n'est vue » alors que ce passage du jeu est lu au début de la vidéo 2 (recouvrement mesuré, P1-2250)."""
from analytics.cli import short_part_gaps
from services.analysis_diagnostics import short_captured_parts
from services.youtube_parts import aggregate_captures, mark_short_parts_refilmed
from tests.test_goals_across_video_parts_p1_865 import _capture
from tests.test_youtube_parts_overlap_p1_1544 import _readings


def _case(first_end, second_start=0):
    auto = aggregate_captures([_capture(1, 0.0, _readings(0, first_end, 4)),
                               _capture(2, 90.0, _readings(second_start, 160, 4))], 2)["automatic"]
    short = [{"part": 1, "offset_s": 0.0, "captured_s": float(first_end), "duration_s": 90.0,
              "earlier_longer_s": None, "start_s": 0.0}]
    return auto, mark_short_parts_refilmed(short, auto.get("overlap_windows"))


def test_short_part_fully_shown_again_by_next_video():
    auto, short = _case(28)
    assert short[0]["refilmed_in_next"]["part"] == 2
    out = short_captured_parts(auto["observations"], short)
    label = out[0]["label"]
    assert "remontrée au début de la vidéo 2" in label and "dès le début de la vidéo 1" in label
    assert "rien n’y manque" in label
    assert "pas encore mesuré" not in label and "aucune action de ce passage" not in label
    assert "recapturer la partie 1" not in label
    # page Statistiques : aucun morceau « fin de la partie 1 du lien, pas encore capturée »
    assert short_part_gaps(out, 480) == []


def test_next_video_resumes_later_only_the_gap_stays_uncaptured():
    # fenêtre mesurée (forme de P1-2250) : la vidéo 2 reprend 30 s avant la fin de la vidéo 1 ; vidéo 1 capturée 0:28
    win = {"parts": [1, 2], "seconds": 30.0, "junction_second": 90.0, "kind": "youtube", "refilmed_seconds": 0.0,
           "shift": 30.0, "previous_captured_s": 28.0}
    short = mark_short_parts_refilmed([{"part": 1, "offset_s": 0.0, "captured_s": 28.0, "duration_s": 90.0,
                                        "earlier_longer_s": None, "start_s": 0.0}], [win])
    assert "refilmed_in_next" not in short[0] and short[0]["next_resumes_s"] == 60.0
    obs = _readings(0, 28, 4) + [dict(r, second=r["second"] + 30) for r in _readings(60, 160, 4)]
    out = short_captured_parts(obs, short)[0]
    assert out["to_s"] == 60.0 and out["offset_s"] == 0.0
    assert "de 0:28 à 1:00 de la chronologie du match, pas encore mesuré" in out["label"]
    assert "la vidéo 2 reprend le jeu de la partie 1 à 1:00" in out["label"]


def test_without_overlap_unchanged():
    auto = aggregate_captures([_capture(1, 0.0, _readings(0, 28, 4)),
                               _capture(2, 90.0, _readings(90, 160, 4))], 2)["automatic"]
    short = [{"part": 1, "offset_s": 0.0, "captured_s": 28.0, "duration_s": 90.0, "earlier_longer_s": None,
              "start_s": 0.0}]
    marked = mark_short_parts_refilmed(short, auto.get("overlap_windows"))
    assert marked == short
    label = short_captured_parts(auto["observations"], marked)[0]["label"]
    assert "pas encore mesuré" in label and "recapturer la partie 1 en entier" in label
