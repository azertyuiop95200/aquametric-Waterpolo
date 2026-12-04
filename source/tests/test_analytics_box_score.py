"""Feuille de match en totaux par joueuse : importée telle quelle, jamais datée, comparée au codage."""
from analytics import box_score
from analytics import events as ev
from analytics.app_bridge import team_aliases

SHEET = """Team;Cap;Name;Goals;Shots;EF;Saves
Nice;1;Durand;0;0;0;9
Nice;5;Martin;3;6;2;
Lille;#4;Petit;2;5;1;
TOTAL;;;5;11;3;9
"""


def test_detects_box_score_versus_event_log():
    assert box_score.is_box_score(SHEET)
    assert not box_score.is_box_score('periode,chrono,equipe,joueur,type,issue\n')
    assert not box_score.is_box_score('equipe,joueur,nom\n')


def test_parse_maps_vocabulary_team_names_and_skips_total():
    rows, errors = box_score.parse_files([('feuille.csv', SHEET)], team_aliases('Nice', 'Lille'))
    assert not errors, errors
    assert len(rows) == 3
    martin = next(r for r in rows if r['joueur'] == '5')
    assert martin == {'equipe': 'A', 'joueur': '5', 'nom': 'Martin', 'buts': 3, 'tirs': 6, 'exclusions': 2}
    assert next(r for r in rows if r['joueur'] == '4')['equipe'] == 'B'
    tot = box_score.team_totals(rows)
    assert tot['A'] == {'buts': 3, 'tirs': 6, 'exclusions': 2, 'arrets': 9}
    assert 'arrets' not in tot['B']  # absent ≠ zéro
    assert box_score.from_csv(box_score.to_csv(rows)) == rows


def test_invalid_rows_rejected_not_guessed():
    text = 'equipe,joueur,buts,tirs\nA,3,4,2\nA,5,-1,\nC,6,1,1\nA,7,x,\nA,8,1,2\nA,8,1,2\n'
    rows, errors = box_score.parse_files([('f.csv', text)])
    assert [r['joueur'] for r in rows] == ['8']
    assert len(errors) == 5 and any('buts ≤ tirs' in e for e in errors) and any('déjà présente' in e for e in errors)


def test_comparison_with_coding_and_html():
    rows, _ = box_score.parse_files([('feuille.csv', SHEET)], team_aliases('Nice', 'Lille'))
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,5,tir,but\n'
                              '1,5:00,A,5,tir,but\n1,4:00,B,4,tir,but\n1,3:00,A,5,exclusion,\n')
    names = {'A': 'Nice', 'B': 'Lille'}
    msgs = box_score.compare_with_coding(rows, coded, names)
    assert 'Lille : 2 but(s) sur la feuille importée, 1 dans le codage.' in msgs
    assert any('Nice #5 : 2 exclusions sur la feuille, 1' in m for m in msgs)
    assert not any('Nice #5 : 3 buts' in m for m in msgs)
    html = box_score.render_html(rows, names, msgs)
    assert 'id="feuilleTotaux"' in html and 'Total Nice' in html and 'Durand' in html and 'Écarts avec le codage' in html


def test_missing_goals_column_is_not_compared_as_zero_and_shots_are_compared():
    rows, errors = box_score.parse_files([('f.csv', 'equipe,joueur,exclusions\nA,5,1\n')])
    assert not errors, errors
    coded, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,3:00,A,5,exclusion,\n')
    assert box_score.compare_with_coding(rows, coded) == []  # pas de « 0 but sur la feuille » inventé
    rows, _ = box_score.parse_files([('f.csv', 'equipe,joueur,buts,tirs\nA,5,1,4\n')])
    msgs = box_score.compare_with_coding(rows, coded, {'A': 'Nice', 'B': 'Lille'})
    assert msgs == ['Nice #5 : 4 tirs sur la feuille, 1 dans le codage.']


def test_box_score_cap_column_wins_over_player_name():
    """P1-54 : « Player » + « Cap » : le bonnet identifie la joueuse, « Player » devient le nom."""
    from analytics import box_score as bs
    for text in ("Team,Player,Cap,Goals,Shots\nA,Martin,5,2,4\n", "Team,Cap,Player,Goals,Shots\nA,5,Martin,2,4\n"):
        rows, errors = bs.parse_files([("t.csv", text)], {})
        assert not errors and rows[0]['joueur'] == '5' and rows[0]['nom'] == 'Martin'
    rows, _ = bs.parse_files([("t.csv", "Team,Cap,Player,Name,Goals\nA,5,Martin,Léa Martin,2\n")], {})
    assert rows[0]['nom'] == 'Léa Martin'
