"""P1-211 : une colonne « partie » valant « inf » ou « 1e999 » faisait planter l'import entier (OverflowError -> 500)."""
from analytics.app_bridge import merge_csv_files


def _csv(part):
    return ("periode,chrono,equipe,joueur,type,issue,video_s,partie\n"
            f"1,7:00,A,7,tir,but,12,{part}\n"
            "1,6:00,B,3,tir,arret,30,1\n")


def test_infinite_part_is_rejected_not_crashing():
    for value in ('inf', '-inf', '1e999', 'Infinity'):
        text, parsed, errors, _ = merge_csv_files([('m.csv', _csv(value))], conflicts=[], part_offsets=[0, 600])
        assert len(parsed) == 1, value
        assert any('illisible' in e for e in errors), (value, errors)


def test_valid_part_still_offsets_video():
    text, parsed, errors, _ = merge_csv_files([('m.csv', _csv('2'))], conflicts=[], part_offsets=[0, 600])
    assert not errors
    assert sorted(e['video_s'] for e in parsed) == [30.0, 612.0]
