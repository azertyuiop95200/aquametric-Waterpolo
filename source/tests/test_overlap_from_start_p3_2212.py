"""P3-2212 (sonde 661 `sonde_deux_fichiers.py --doublon video-reenc-avant`) : « 0 Q1 copie.mp4 » triée avant « Q1.mp4 » : le fichier
2 reprend dès le DÉBUT du fichier 1 (tout le fichier 1 est revu), mais seul « reprend environ 1:30 avant la fin du fichier 1 »
était dit, sans « même partie importée deux fois ? » (dit quand la copie est placée plus loin, P1-2201)."""
from analytics.cli import generate_report
from services.analysis_diagnostics import overlaps_note, uploaded_parts_overlaps

PARTS = [{"index": 1, "name": "0 Q1 copie.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Q1.mp4", "offset": 90.0, "duration": 90.0}]


def _q1(offset):
    return [{"second": offset + t, "period": 1, "clock_seconds": 90 - round(t), "home_score": 1 if t >= 30 else 0,
             "away_score": 0} for t in (0.5, 12.8, 25.7, 38.5, 51.4, 64.2, 77.1, 89.5)]


def test_whole_previous_file_replayed_said():
    laps = uploaded_parts_overlaps(_q1(0.0) + _q1(90.0), PARTS)
    assert len(laps) == 1 and laps[0].get("from_start") is True
    note = overlaps_note(laps)
    assert "reprend environ 1 min 29 s avant la fin du fichier 1 (0 Q1 copie.mp4)" in note or "1 min 30 s" in note
    assert "il reprend dès le début du fichier 1 : même partie importée deux fois ?" in note
    html, _ = generate_report("periode,chrono,equipe,joueur,type,issue,video_s\n", team_names=("Granville", "Lille"),
                              meta={"fichiers_recouvrement": laps})
    assert "(il reprend dès le début du fichier 1 : même partie importée deux fois ?)" in html


def test_partial_overlap_unchanged():
    lap = {"parts": [1, 2], "names": ["Partie1.mp4", "Partie2.mp4"], "seconds": 19.8, "junction_second": 90.0,
           "method": "reversal"}
    assert "même partie importée deux fois" not in overlaps_note([lap])
    html, _ = generate_report("periode,chrono,equipe,joueur,type,issue,video_s\n", team_names=("Granville", "Lille"),
                              meta={"fichiers_recouvrement": [lap]})
    assert "dès le début du fichier" not in html
