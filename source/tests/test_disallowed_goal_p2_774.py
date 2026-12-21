"""P2-774 : « But refusé / annulé / Goal disallowed » : jamais compté but, refus motivé, compté tir non marqué rejeté."""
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


def test_disallowed_goal_is_rejected_with_reason():
    rows, errors, _ = _import(["But refusé", "But annulé", "Goal disallowed", "But non valide"])
    assert len(rows) == 1 and rows[0]['issue'] == 'but'
    assert len(errors) == 4
    assert all("pas un but au score" in e for e in errors)


def test_disallowed_goal_counts_as_rejected_non_goal_shot():
    _, errors, sink = _import(["But refusé", "Goal disallowed"])
    assert app_bridge.rejected_shots(errors, sink) == {
        "A": {"tirs": 2, "non_marques": 2, "bonnets_non_marques": ["6", "7"]}}
