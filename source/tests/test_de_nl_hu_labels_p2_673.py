"""P2-673 : penalty hongrois (« büntető »), arrêt néerlandais (« gestopt »), poteau seul en type, « kontra »."""
import pytest

from analytics.app_bridge import merge_csv_files


def _merge(typ, issue=""):
    csv = f"periode;chrono;equipe;bonnet;type;issue\n1;05:00;A;5;{typ};{issue}\n"
    text, _p, errors, _d = merge_csv_files([("f.csv", csv.encode())])
    lines = text.splitlines()
    rows = [dict(zip(lines[0].split(','), l.split(','))) for l in lines[1:]]
    return rows, errors


@pytest.mark.parametrize("typ,issue,expected", [
    ("Büntető", "Gól", ("tir", "but", "penalty")),
    ("Büntetődobás", "Védett", ("tir", "arret", "penalty")),
    ("Schot", "Gestopt", ("tir", "arret", "")),
    ("Schot", "Gehouden", ("tir", "arret", "")),
    ("Strafworp", "Gestopt", ("tir", "arret", "penalty")),
    ("Pfosten", "", ("tir", "poteau", "")),
    ("Latte", "", ("tir", "poteau", "")),
    ("Kapufa", "", ("tir", "poteau", "")),
    ("Paal", "", ("tir", "poteau", "")),
    ("Lövés - Kontra", "Gól", ("tir", "but", "contre_attaque")),
])
def test_label_read(typ, issue, expected):
    rows, errors = _merge(typ, issue)
    assert not errors, errors
    assert (rows[0]["type"], rows[0]["issue"], rows[0]["situation"]) == expected


def test_bunteto_alone_refused_with_reason_like_penalty():
    rows, errors = _merge("Büntető")
    assert not rows and errors and "penalty" in errors[0] and "type inconnu" not in errors[0]


def test_lat_alone_not_guessed():
    rows, errors = _merge("Lat")
    assert not rows and errors
