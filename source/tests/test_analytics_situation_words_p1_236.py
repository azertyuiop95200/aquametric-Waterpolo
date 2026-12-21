"""P1-236 : situations écrites sans ambiguïté mais rejetées (« situation inconnue ») : « Extra man », « Man advantage »,
« Short-handed », « Penalty kill », « Fast break », « Penalty shot », « 6-5 » / « 6:5 ». « PP » reste refusé."""
import pytest

from analytics.app_bridge import merge_csv_files


def _situation(value):
    text = f"periode,chrono,equipe,joueur,type,issue,situation\n1,5:00,A,7,tir,but,{value}\n".encode()
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    return [r["situation"] for r in parsed], errors


@pytest.mark.parametrize("value,expected", [
    ("Extra man", "superiorite"), ("Man Advantage", "superiorite"), ("6-5", "superiorite"), ("6:5", "superiorite"),
    ("5-6", "inferiorite"), ("short-handed", "inferiorite"), ("Penalty kill", "inferiorite"), ("6-6", "jeu_place"),
    ("Fast break", "contre_attaque"), ("Penalty shot", "penalty")])
def test_unambiguous_words_read(value, expected):
    assert _situation(value) == ([expected], [])


def test_abbreviation_still_refused():
    sits, errors = _situation("PP")
    # P2-777 : toujours refusé, désormais avec la raison (power play ou penalty ?) au lieu de « situation inconnue ».
    assert sits == [] and "« PP »" in errors[0] and "jamais devinée" in errors[0]
