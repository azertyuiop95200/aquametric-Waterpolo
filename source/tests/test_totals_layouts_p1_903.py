"""P1-903 : feuilles de totaux dans d'autres mises en page (une colonne par joueuse, en-tête sur deux lignes, buts par période)."""
from analytics import box_score
from analytics.app_bridge import team_aliases

ALIASES = team_aliases('Granville', 'Cherbourg')


def _read(text, name='f.csv'):
    ignored = []
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([(name, text)], ALIASES, ignored=ignored)
    return rows, errors, ' '.join(ignored)


def test_one_column_per_player():
    text = 'Bonnet;1;5;7;Total\nNom;Léa;Ana;Zoé;\nButs;0;3;1;4\nTirs;0;6;2;8\nArrêts;8;;;8\n'
    rows, errors, ignored = _read(text, 'Granville.csv')
    assert not errors and not ignored
    assert [(r['equipe'], r['joueur'], r['nom'], r['buts'], r['tirs'], r.get('arrets')) for r in rows] == [
        ('A', '1', 'Léa', 0, 0, 8), ('A', '5', 'Ana', 3, 6, None), ('A', '7', 'Zoé', 1, 2, None)]


def test_one_column_per_player_two_teams_with_different_rows():
    text = 'Granville\nBonnet;5;7\nButs;3;1\nTirs;6;2\n\nCherbourg\nBonnet;4\nTirs;5\nPertes;2\nButs;1\n'
    rows, errors, _ = _read(text)
    assert not errors
    assert [(r['equipe'], r['joueur'], r['buts'], r['tirs'], r.get('pertes')) for r in rows] == [
        ('A', '5', 3, 6, None), ('A', '7', 1, 2, None), ('B', '4', 1, 5, 2)]


def test_same_statistic_twice_is_not_chosen():
    assert not box_score.is_box_score('Bonnet;5;7\nButs;3;1\nButs;2;1\n')


def test_two_line_header_never_gives_the_first_sub_column_as_the_total():
    text = 'Équipe;Bonnet;Buts;;Tirs;;Pertes\n;;6c6;6c5;6c6;6c5;\nGranville;5;2;1;4;2;3\n'
    rows, errors, ignored = _read(text)
    assert not errors and 'Buts 6c6' in ignored
    assert 'buts' not in rows[0] and (rows[0]['buts_sup'], rows[0]['tirs_sup'], rows[0]['pertes']) == (1, 2, 3)


def test_goals_by_period_are_added_only_when_complete():
    text = 'Équipe;Bonnet;Buts Q1;Buts Q2;Buts Q3;Buts Q4\nGranville;5;1;0;2;\nGranville;7;;;;\n'
    rows, errors, _ = _read(text)
    assert not errors and rows[0]['buts'] == 3 and 'buts' not in rows[1]
    assert not box_score.is_box_score('Équipe;Bonnet;Buts Q1;Buts Q2\nGranville;5;1;0\n')
    rows, errors, ignored = _read(text.replace('Buts Q4\n', 'Buts Q4;Buts\n').replace('2;\n', '2;0;4\n'))
    assert rows[0]['buts'] == 4  # la colonne « Buts » de la feuille prime


def test_unreadable_period_cell_is_refused():
    rows, errors, _ = _read('Équipe;Bonnet;Buts Q1;Buts Q2;Buts Q3;Buts Q4\nGranville;5;1;a;2;0\n')
    assert not rows and '1 + a + 2 + 0' in errors[0]


def test_usual_sheets_are_untouched():
    for text in ('Équipe;Bonnet;Buts;Tirs\nGranville;5;3;6\n', 'Granville\nBonnet;Buts\n5;3\nCherbourg\nBonnet;Buts\n4;1\n',
                 'periode,chrono,equipe,joueur,type\n1,7:00,A,5,but\n', '', 'Bonnet'):
        assert box_score._relayout(text) == text
