"""P2-776 : issue de tir en oui / non, 1 / 0 : refus motivé (jamais devinée) ; « non » / « 0 » comptés tirs non marqués."""
from analytics import app_bridge


def _import(issues):
    sink = {}
    token = app_bridge.REJECTED_ROWS.set(sink)
    lines = ["periode,chrono,equipe,bonnet,type,issue", "1,7:30,A,5,tir,but"]
    lines += [f"1,{7 - i}:00,A,{6 + i},tir,{issue}" for i, issue in enumerate(issues)]
    try:
        _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", "\n".join(lines).encode())])
    finally:
        app_bridge.REJECTED_ROWS.reset(token)
    return rows, errors, sink


def test_binary_issues_rejected_with_reason():
    rows, errors, _ = _import(["1", "0", "Oui", "Non", "yes", "no"])
    assert len(rows) == 1 and rows[0]['issue'] == 'but'
    assert len(errors) == 6
    assert all("réponse oui / non" in e and "jamais deviné" in e for e in errors)
    assert "« Non »" in errors[3]
    assert "seulement tir cadré" in errors[0] and "arrêté, hors cadre ou contré" in errors[1]


def test_binary_no_counts_as_rejected_non_goal_shot():
    _, errors, sink = _import(["0", "Non", "1", "oui"])
    assert app_bridge.rejected_shots(errors, sink) == {
        "A": {"tirs": 4, "non_marques": 2, "bonnets_non_marques": ["6", "7"]}}
