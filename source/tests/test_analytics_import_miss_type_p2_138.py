"""« Miss » / « Missed shot » codé comme type = tir hors cadre (P2-138)."""
from analytics.app_bridge import merge_csv_files


def test_miss_type_is_an_off_target_shot():
    raw = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,Miss,\n1,6:30,B,4,Missed shot,\n"
           "1,6:00,A,3,Miss,Goal\n").encode()
    _, parsed, errors, _ = merge_csv_files([('m.csv', raw)])
    assert sorted((e['equipe'], e['type'], e['issue']) for e in parsed) == [('A', 'tir', 'hors_cadre'),
                                                                           ('B', 'tir', 'hors_cadre')]
    assert len(errors) == 1 and 'ligne 4' in errors[0], errors  # « Miss » + « Goal » : contradiction listée
