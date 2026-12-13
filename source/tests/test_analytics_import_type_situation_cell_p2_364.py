"""P2-364 : tir + situation (et éventuellement issue) dans la même case de type (« Shot - Man up » + issue « Goal »,
« Shot - Goal - Counter », « Tir / 6c5 / but ») ; colonne situation ou issue contradictoire = jamais tranché ; situation
seule sans issue de tir = refus (jamais deviné)."""
from analytics.app_bridge import merge_csv_files


def _rows(cells):
    text = "Period,Clock,Team,Cap,Event,Result,Situation\n" + "".join(
        f"1,{7 - i}:00,A,4,{t},{r},{s}\n" for i, (t, r, s) in enumerate(cells))
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    return [(e['type'], e['issue'], e['situation']) for e in parsed], errors


def test_shot_situation_in_one_cell_is_read():
    parsed, errors = _rows([("Shot - Man up", "Goal", ""), ("Shot - Goal - Counter", "", ""), ("Tir / 6c5 / but", "", ""),
                            ("Shot - Counter - Saved", "", ""), ("Shot - Man up", "Goal", "6x5")])
    assert not errors, errors
    assert parsed == [('tir', 'but', 'superiorite'), ('tir', 'but', 'contre_attaque'), ('tir', 'but', 'superiorite'),
                      ('tir', 'arret', 'contre_attaque'), ('tir', 'but', 'superiorite')]


def test_contradictory_or_incomplete_cells_are_refused():
    parsed, errors = _rows([("Shot - Man up", "Goal", "man down"), ("Shot - Man up", "", ""),
                            ("Penalty - Man up", "Goal", "")])
    assert parsed == [] and len(errors) == 3, (parsed, errors)
