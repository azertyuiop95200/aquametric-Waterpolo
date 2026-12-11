"""P1-336 : la carte « Périodes détectées » affiche « Période 2 » (et non un « 2 » seul) et transmet le numéro lu."""
from analysis_result_clean_v2 import _period_rows


def test_period_rows_keep_number_and_readable_label():
    rows = _period_rows({"automatic": {"periods": [
        {"period": 2, "start_second": 0.0, "end_second": 119.8, "confidence": "élevée"},
        {"label": "Mi-temps", "start": 120, "end": 200},
    ]}})
    assert rows[0]["label"] == "Période 2" and rows[0]["number"] == 2
    assert rows[1]["label"] == "Mi-temps" and rows[1]["number"] is None
