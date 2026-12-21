"""P2-365 : issue ET situation du tir dans la case issue (« Goal - 6x5 », « Goal / Counter », « Saved (man up) ») ; avant :
« issue de tir inconnue 'goal_6x5' », tir perdu. Colonne situation contradictoire, ou 2ᵉ partie inconnue : refus listé."""
from analytics.app_bridge import merge_csv_files


def _rows(cells):
    text = "Period,Clock,Team,Cap,Event,Result,Situation\n" + "".join(
        f"1,{7 - i}:00,A,4,{t},{r},{s}\n" for i, (t, r, s) in enumerate(cells))
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    return [(e['type'], e['issue'], e['situation']) for e in parsed], errors


def test_issue_and_situation_in_the_issue_cell_are_read():
    parsed, errors = _rows([("Shot", "Goal - 6x5", ""), ("Shot", "Goal / Counter", ""), ("Shot", "Saved (man up)", ""),
                            ("Shot", "Goal - 6x5", "6c5"), ("Man up shot", "Goal - 6x5", "")])
    assert not errors, errors
    assert parsed == [('tir', 'but', 'superiorite'), ('tir', 'but', 'contre_attaque'), ('tir', 'arret', 'superiorite'),
                      ('tir', 'but', 'superiorite'), ('tir', 'but', 'superiorite')]


def test_contradictions_or_unknown_parts_are_refused():
    parsed, errors = _rows([("Shot", "Goal - 6x5", "man down"), ("Shot", "Saved - Corner", ""),
                            ("Man up shot", "Goal - Counter", "")])
    assert parsed == [] and len(errors) == 3, (parsed, errors)
