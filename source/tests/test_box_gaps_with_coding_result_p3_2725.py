"""P3-2725 (sonde 712 `sonde_deux_fichiers.py --duree 8:00 --code-lille 6:30 --feuilles ecart --tableaux juste --xlsx fichiers`) :
page résultat / rapport exporté — écart tableau d'équipes / feuille par joueuse dit sans rappeler lequel compte comme le codage."""
from analysis_result_clean_v2 import _box_gaps_with_coding, _with_coded_box_gaps

SUMMARY = {"names": {"A": "Granville", "B": "Lille"}, "score": {"A": 2, "B": 1}, "missing_periods": [3, 4],
           "period_labels": ["P1", "P2"]}
GAP = "Buts : Granville 2 dans le tableau, 3 sur la feuille par joueuse"


def test_codage_comme_le_tableau():
    assert _box_gaps_with_coding([GAP], SUMMARY) == [
        GAP + " (le codage, P1, P2 seulement, en compte 2, comme le tableau)"]
    full = {**SUMMARY, "missing_periods": [], "score": {"A": 3, "B": 1}}
    assert _box_gaps_with_coding([GAP], full) == [GAP + " (le codage en compte 3, comme la feuille)"]
    two = "Buts : Granville 2 dans le tableau, 3 sur la feuille par joueuse ; Lille 0 dans le tableau, 2 sur la feuille par joueuse"
    out = _box_gaps_with_coding([two], full)[0]
    assert out.endswith("Lille 0 dans le tableau, 2 sur la feuille par joueuse")  # Lille : codage (1) ni l'un ni l'autre
    assert "en compte 3, comme la feuille) ; Lille" in out


def test_inchange_sinon():
    other = "Tirs : Granville 9 dans le tableau, 8 sur la feuille par joueuse"
    assert _box_gaps_with_coding([other], SUMMARY) == [other]
    assert _box_gaps_with_coding([GAP], None) == [GAP]
    assert _box_gaps_with_coding([GAP], {**SUMMARY, "score": {"A": None, "B": 1}}) == [GAP]
    assert _with_coded_box_gaps(None, SUMMARY, "box_gaps") is None
    ts = {"box_gaps": [GAP], "goals": {}}
    assert "comme le tableau" in _with_coded_box_gaps(ts, SUMMARY, "box_gaps")["box_gaps"][0]
    assert ts["box_gaps"] == [GAP]  # non modifié en place
