"""P3-2772 (sonde 717 `sonde_youtube_capture.py --parties 2 --debut 30 --lille-saut …`) : « Périodes détectées » d'un lien
YouTube en 2 parties affichait « Partie 1 · 1 » / « Partie 2 · 2 » (numéro de période seul, lu comme un nombre) alors
qu'une capture unique affiche « Période 1 ». → « Partie 1 · P1 »."""
from services import youtube_parts as yp


def _cap(part, offset, periods):
    return {"part": part, "offset_s": offset,
            "vision": {"available": True, "duration_seconds": 90, "sample_count": 10, "engine": "rapid-v1", "active_windows": [],
                       "limitations": []},
            "automatic": {"available": True, "periods": periods, "observations": [], "candidates": [], "limitations": [], "summary": {}}}


def test_period_number_only_gets_p_label():
    out = yp.aggregate_captures([_cap(1, 0.0, [{"period": 1, "start_second": 30.0, "end_second": 119.9}]),
                                 _cap(2, 120.0, [{"period": 2, "start_second": 0.0, "end_second": 89.9}])], total_parts=2)
    assert [p["label"] for p in out["automatic"]["periods"]] == ["Partie 1 · P1", "Partie 2 · P2"]


def test_written_label_kept():
    out = yp.aggregate_captures([_cap(1, 0.0, [{"period": 1, "label": "Q1 (tableau)"}]),
                                 _cap(2, 90.0, [{"name": "Mi-temps"}])], total_parts=2)
    assert [p["label"] for p in out["automatic"]["periods"]] == ["Partie 1 · Q1 (tableau)", "Partie 2 · Mi-temps"]
