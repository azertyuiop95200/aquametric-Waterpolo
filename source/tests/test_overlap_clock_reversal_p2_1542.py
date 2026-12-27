"""P2-1542 : parties vidéo qui se recouvrent de 20 s, lectures du tableau espacées (~13 s) : un seul chrono commun lu aux
deux bouts, la mesure P2-1470 (3 écarts concordants) ne disait rien (sonde du passage 578). Le chrono qui RECULE à la
jonction, dans la même période, confirmé par deux lectures qui tournent normalement de chaque côté, suffit à le dire."""
from services.analysis_diagnostics import overlaps_note, uploaded_parts_overlaps

PARTS = [{"index": 1, "name": "Partie1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Partie2.mp4", "offset": 90.0, "duration": 90.0}]


def _r(second, clock, home=1, away=0, period=1):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": home, "away_score": away}


# Lectures réelles de la sonde : Partie1 Q1 3:00 → 1:30, Partie2 Q1 1:50 → 0:20 (20 s en commun).
SONDE = [_r(0.0, 180, 0), _r(12.84, 167, 0), _r(64.2, 115, 0), _r(77.04, 103), _r(89.88, 90), _r(102.71, 97),
         _r(115.55, 84), _r(141.23, 58, 1, 1), _r(179.75, 20, 1, 1)]


def test_clock_reversal_at_junction_said():
    found = uploaded_parts_overlaps(SONDE, PARTS)
    assert len(found) == 1 and found[0]["parts"] == [1, 2] and abs(found[0]["seconds"] - 20) <= 1
    note = overlaps_note(found)
    assert "le fichier 2 (Partie2.mp4) reprend environ 20 s avant la fin du fichier 1 (Partie1.mp4)" in note
    assert "chrono du tableau qui recule à la jonction" in note


def test_no_reversal_or_unconfirmed_nothing_said():
    follow = [_r(77.04, 103), _r(89.88, 90), _r(102.71, 77), _r(115.55, 64)]  # fichiers qui se suivent
    assert uploaded_parts_overlaps(follow, PARTS) == []
    single = [_r(89.88, 90), _r(102.71, 97), _r(115.55, 84)]  # une seule lecture avant la jonction
    assert uploaded_parts_overlaps(single, PARTS) == []
    stopped = [_r(77.04, 90), _r(89.88, 90), _r(102.71, 97), _r(115.55, 84)]  # chrono arrêté : rien d'affirmé
    assert uploaded_parts_overlaps(stopped, PARTS) == []
    other_period = [_r(77.04, 103), _r(89.88, 90), _r(102.71, 470, period=2), _r(115.55, 457, period=2)]
    assert uploaded_parts_overlaps(other_period, PARTS) == []
    lower_score = [_r(77.04, 103, 2), _r(89.88, 90, 2), _r(102.71, 97, 3), _r(115.55, 84, 3)]  # score plus haut : OCR ?
    assert uploaded_parts_overlaps(lower_score, PARTS) == []



def test_statistics_page_banner_says_how():
    from analytics.cli import generate_report
    csv = "periode,chrono,equipe,joueur,type,issue,video_s\n1,1:45,A,4,tir,but,75\n1,1:00,B,9,tir,but,140\n"
    lap = {"parts": [1, 2], "names": ["Partie1.mp4", "Partie2.mp4"], "seconds": 19.8, "junction_second": 90.0,
           "method": "reversal"}
    html, errors = generate_report(csv, team_names=("Granville", "Lille"), meta={"fichiers_recouvrement": [lap]})
    assert not errors
    assert "Fichiers vidéo qui se recouvrent (chrono du tableau qui recule à la jonction)" in html
    assert "le fichier 2 (Partie2.mp4) reprend environ 0:20 avant la fin du fichier 1 (Partie1.mp4)" in html
    assert "avec les mêmes valeurs n’est comptée qu’une fois" in html
