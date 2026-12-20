"""P2-780 : abréviations de box score NCAA / USA WP en type (« Sht », « Ast », « Sv », « Stl », « Blk », « Exc »)."""
from analytics import app_bridge

CSV = """periode,chrono,equipe,bonnet,type,issue
1,7:00,A,5,Sht,but
1,7:00,A,8,Ast,
1,6:00,A,1,Sv,
1,5:00,B,4,Stl,
1,4:00,B,3,Blk,
1,3:00,B,2,Exc,"""


def test_box_score_abbreviations_read():
    _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", CSV.encode())])
    assert errors == []
    got = [(r['equipe'], r['type'], r['issue'], r['joueur'], r.get('joueur2', ''), r.get('gardienne', '')) for r in rows]
    assert got == [('A', 'tir', 'but', '5', '8', ''), ('B', 'tir', 'arret', '', '', '1'),
                   ('B', 'interception', '', '4', '', ''), ('B', 'contre', '', '3', '', ''),
                   ('B', 'exclusion', '', '2', '', '')]


def test_ambiguous_box_score_abbreviation_still_refused():
    _, rows, errors, _ = app_bridge.merge_csv_files(
        [("m.csv", b"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,1,GA,")])
    assert rows == [] and "type inconnu 'ga'" in errors[0]
