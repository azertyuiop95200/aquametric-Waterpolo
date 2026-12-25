"""P2-1409 : colonne « Play » (exports play-by-play) lue comme type d'action, seulement sans autre colonne de type."""
from analytics.app_bridge import merge_csv_files


def _rows(text):
    csv_text, _rows, errors, _dup = merge_csv_files([('pbp.csv', text)])[:4]
    return csv_text.strip().splitlines()[1:], errors


def test_play_column_alone_is_the_action_type():
    lines, errors = _rows("Quarter,Clock,Team,Cap,Play,Result\n1,7:30,A,5,Shot,Goal\n1,6:00,B,9,Exclusion,\n")
    assert errors == []
    assert lines[0].startswith('1,7:30,A,5,tir,but')
    assert lines[1].startswith('1,6:00,B,9,exclusion')


def test_play_number_next_to_event_column_is_ignored():
    for text in ("Quarter,Clock,Team,Cap,Play,Event,Result\n1,7:30,A,5,1,Shot,Goal\n",
                 "Quarter,Clock,Team,Cap,Event,Play,Result\n1,7:30,A,5,Shot,2,Goal\n"):
        lines, errors = _rows(text)
        assert errors == []
        assert lines == [lines[0]] and lines[0].startswith('1,7:30,A,5,tir,but')
