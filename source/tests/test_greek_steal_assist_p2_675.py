"""P2-675 : grec « Κλέψιμο » (interception) et « Τελική πάσα » / « Ασίστ » (passe décisive)."""
import pytest

from analytics.app_bridge import merge_csv_files


def _merge(csv):
    text, _p, errors, _d = merge_csv_files([("f.csv", csv.encode())])
    lines = text.splitlines()
    return [dict(zip(lines[0].split(','), l.split(','))) for l in lines[1:]], errors


@pytest.mark.parametrize("typ", ["Κλέψιμο", "Κλεψίματα"])
def test_greek_steal(typ):
    rows, errors = _merge(f"periode;chrono;equipe;bonnet;type\n1;05:00;A;5;{typ}\n")
    assert not errors and rows[0]["type"] == "interception"


@pytest.mark.parametrize("typ", ["Τελική πάσα", "Ασίστ"])
def test_greek_assist_attached_to_goal(typ):
    rows, errors = _merge(f"periode;chrono;equipe;bonnet;type;issue\n1;05:00;A;5;Σουτ;Γκολ\n1;05:00;A;7;{typ};\n")
    assert not errors and len(rows) == 1
    assert (rows[0]["issue"], rows[0]["joueur2"]) == ("but", "7")
