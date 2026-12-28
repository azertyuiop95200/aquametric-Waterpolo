"""P1-1611 : match en plusieurs liens YouTube, partie 1 = Q1–Q2 (sans changement de période parmi ses candidats), partie 2 =
Q3. Le seul changement de période connu est celui de la jonction (« Q2 → Q3 ») : le rapport disait « Période Q1 absente de la
vidéo : aucune action de cette période n'est comptée » alors que la partie 1 montre Q1 au tableau. Une période lue au moins
deux fois de suite n'est plus jamais dite absente ; une période réellement jamais lue l'est toujours."""
from services.analysis_diagnostics import analysis_diagnostics, periods_read
from services.youtube_parts import aggregate_captures
from tests.test_youtube_capture_then_file_p2_1545 import P, _half, _row

PART1 = _half(1, 240, (0, 0), (1, 0))
PART2 = [_row(g + .3, 3, P - g, 1, 0 if g < 200 else 1) for g in range(0, P, 10)]


def test_q1_lue_dans_la_partie_1_jamais_dite_absente():
    agg = aggregate_captures([{"part": 1, "offset_s": 0, "automatic": {"available": True, "observations": PART1}},
                              {"part": 2, "offset_s": 2 * P, "automatic": {"available": True, "observations": PART2}}], 3)
    changes = [c for c in agg["automatic"]["candidates"] if c.get("event_type") == "period_change_candidate"]
    assert changes and changes[0]["evidence"]["before_period"] == 2  # seul changement connu : celui de la jonction
    diag = analysis_diagnostics(agg["automatic"], [])
    assert diag["missing_periods"] == []
    assert "absente" not in diag["message"]


def test_periode_jamais_lue_toujours_dite_absente():
    # Vidéo commencée en Q3 (Q3 → Q4 lu) : Q1, Q2 jamais lues → toujours absentes.
    rows = [_row(g + .3, 3, P - g, 0, 0) for g in range(0, P, 10)] + [_row(P + g + .3, 4, P - g, 0, 0) for g in range(0, P, 10)]
    change = {"event_type": "period_change_candidate", "second": P + .3,
              "evidence": {"before_period": 3, "after_period": 4, "skipped_periods": []}}
    diag = analysis_diagnostics({"observations": rows, "candidates": [change]}, [])
    assert diag["missing_periods"] == [1, 2] and "Périodes Q1, Q2 absentes de la vidéo" in diag["message"]
    # Une lecture isolée de Q2 (erreur d'OCR) ne suffit pas à la dire lue.
    assert 2 not in periods_read(rows[:5] + [_row(55, 2, 300, 0, 0)] + rows[5:])
