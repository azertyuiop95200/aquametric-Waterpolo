"""P2-781 : issue de tir en une lettre (G / S / M / B / P) : refus motivé ; « M » (missed) compté non marqué rejeté."""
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


def test_single_letter_issues_refused_with_reason():
    rows, errors, _ = _import(["G", "S", "M", "B", "P"])
    assert len(rows) == 1 and len(errors) == 5
    assert all("lettre « " in e and "préciser l'issue" in e for e in errors)
    assert "arrêté (saved) ou marqué (scored)" in errors[1]
    assert "but ou contré (blocked)" in errors[3]


def test_missed_letter_counts_as_rejected_non_goal():
    _, errors, sink = _import(["M", "S", "B"])
    assert app_bridge.rejected_shots(errors, sink) == {
        "A": {"tirs": 3, "non_marques": 1, "bonnets_non_marques": ["6"]}}
