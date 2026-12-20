"""P2-775 : abréviations ambiguës des feuilles (« EX », « TO », « E »…) : refus motivé, jamais devinées ; « PEN » = penalty."""
from analytics import app_bridge


def _import(cells):
    lines = ["periode,chrono,equipe,bonnet,type,issue"]
    lines += [f"1,{7 - i}:00,A,{5 + i},{typ},{issue}" for i, (typ, issue) in enumerate(cells)]
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", "\n".join(lines).encode())])
    return rows, errors


def test_ambiguous_abbreviations_rejected_with_reason():
    rows, errors = _import([("EX", ""), ("TO", ""), ("E", ""), ("x", ""), ("EX", "but")])
    assert rows == []
    assert len(errors) == 5
    assert all("ambiguë" in e and "jamais devinée" in e for e in errors)
    assert "temps mort (time-out) ou perte de balle (turnover)" in errors[1]
    assert not any("type inconnu" in e for e in errors)


def test_pen_reads_like_penalty():
    rows, errors = _import([("PEN", "but"), ("Pen", "concede")])
    assert errors == []
    assert (rows[0]['type'], rows[0]['issue'], rows[0]['situation']) == ('tir', 'but', 'penalty')
    assert rows[1]['type'] == 'penalty_concede'


def test_pen_without_issue_explains_like_penalty():
    rows, errors = _import([("PEN", "")])
    assert rows == [] and len(errors) == 1 and "« penalty » sans issue" in errors[0]


def test_full_words_unchanged():
    rows, errors = _import([("Exclusion", ""), ("Temps mort", ""), ("TM", "")])
    assert errors == []
    assert [r['type'] for r in rows] == ['exclusion', 'temps_mort', 'temps_mort']
