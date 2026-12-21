"""P2-674 : « Pogodak » / « Zgoditak » en issue (croate / serbe), « Roubo de bola », « Assistência » (portugais)."""
import pytest

from analytics.app_bridge import merge_csv_files


def _merge(csv):
    text, _p, errors, _d = merge_csv_files([("f.csv", csv.encode())])
    lines = text.splitlines()
    return [dict(zip(lines[0].split(','), l.split(','))) for l in lines[1:]], errors


@pytest.mark.parametrize("typ,issue,expected", [
    ("Peterac", "Pogodak", ("tir", "but", "penalty")),
    ("Udarac", "Pogodak", ("tir", "but", "")),
    ("Šut", "Zgoditak", ("tir", "but", "")),
])
def test_croatian_goal_as_issue(typ, issue, expected):
    rows, errors = _merge(f"periode;chrono;equipe;bonnet;type;issue\n1;05:00;A;5;{typ};{issue}\n")
    assert not errors, errors
    assert (rows[0]["type"], rows[0]["issue"], rows[0]["situation"]) == expected


@pytest.mark.parametrize("typ", ["Roubo de bola", "Bola roubada", "Roubo"])
def test_portuguese_steal_is_interception(typ):
    rows, errors = _merge(f"periode;chrono;equipe;bonnet;type\n1;05:00;A;5;{typ}\n")
    assert not errors and rows[0]["type"] == "interception"


def test_portuguese_assist_attached_to_goal():
    rows, errors = _merge("periode;chrono;equipe;bonnet;type;issue\n1;05:00;A;5;Arremesso;Gol\n"
                          "1;05:00;A;7;Assistência;\n")
    assert not errors and len(rows) == 1
    assert (rows[0]["issue"], rows[0]["joueur2"]) == ("but", "7")


@pytest.mark.parametrize("typ", ["Defesa", "Finalização"])
def test_ambiguous_portuguese_words_not_guessed(typ):
    rows, errors = _merge(f"periode;chrono;equipe;bonnet;type\n1;05:00;A;5;{typ}\n")
    assert not rows and errors
