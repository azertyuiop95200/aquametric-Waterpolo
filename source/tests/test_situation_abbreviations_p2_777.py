"""P2-777 : colonne situation « MU » / « MD » / « FB » / « PEN » lues ; « PP » / « X » / « EX » refusées avec la raison."""
from analytics import app_bridge


def _import(cells, header="periode,chrono,equipe,bonnet,type,issue,situation"):
    lines = [header] + [f"1,{7 - i}:00,A,{5 + i},{c}" for i, c in enumerate(cells)]
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", "\n".join(lines).encode())])
    return rows, errors


def test_unambiguous_situation_abbreviations_read():
    rows, errors = _import(["tir,but,MU", "tir,arret,MD", "tir,but,FB", "tir,but,PEN"])
    assert errors == []
    assert [r['situation'] for r in rows] == ['superiorite', 'inferiorite', 'contre_attaque', 'penalty']


def test_shot_type_with_abbreviation():
    rows, errors = _import(["Goal MU,", "Shot FB,saved"], header="periode,chrono,equipe,bonnet,type,issue")
    assert errors == []
    assert [(r['type'], r['issue'], r['situation']) for r in rows] == [
        ('tir', 'but', 'superiorite'), ('tir', 'arret', 'contre_attaque')]


def test_ambiguous_situation_abbreviations_refused_with_reason():
    rows, errors = _import(["tir,but,PP", "tir,but,X", "tir,but,EX"])
    assert rows == [] and len(errors) == 3
    assert all("jamais devinée" in e for e in errors)
    assert "power play" in errors[0] and "infériorité" in errors[1]
    assert not any("situation inconnue" in e for e in errors)
