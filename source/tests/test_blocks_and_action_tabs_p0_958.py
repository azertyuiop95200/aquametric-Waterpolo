"""P1-955, P0-958, P1-959 : bloc « Gardiennes » avec ses propres colonnes, onglet d'une joueuse par quart avec total, un onglet par action sans temps."""
import pytest

from analytics import box_score, roster_sheet
from analytics.app_bridge import team_aliases
from tests.test_match_in_several_sheets_p0_944 import _book, _import, _players, client  # noqa: F401

ALIASES = team_aliases('Granville', 'Cherbourg')


def _rows(text, label='z.csv', **more):
    rows, errors = box_score.parse_files([(label, text)], ALIASES, **more)
    return {(r['equipe'], r['joueur']): {k: v for k, v in r.items() if k not in ('equipe', 'joueur', 'nom')} for r in rows}, errors


def test_goalkeeper_block_keeps_its_own_columns():
    # avant : « Arrêts ; Buts encaissés » lus « Buts ; Tirs » : 1 but en 6 tirs pour la gardienne, sans un mot
    rows, errors = _rows('Granville\nN°;Nom;Buts;Tirs\n5;Ana;2;3\nGardiennes\nN°;Nom;Arrêts;Buts encaissés\n1;Zoé;1;6\nCherbourg\nN°;Nom;Buts;Tirs\n4;Eva;1;2\n')
    assert rows == {('A', '5'): {'buts': 2, 'tirs': 3}, ('A', '1'): {'arrets': 1, 'buts_encaisses': 6}, ('B', '4'): {'buts': 1, 'tirs': 2}} and errors == []
    rows, errors = _rows('N°;Équipe;Buts;Tirs\n1;Granville;0;1\n4;Cherbourg;1;2\n\nN°;Équipe;Arrêts;Buts encaissés\n1;Granville;1;6\n')
    assert rows[('A', '1')] == {'buts': 0, 'tirs': 1, 'arrets': 1, 'buts_encaisses': 6} and errors == []


def test_columns_in_another_order_or_unread_in_the_second_block():
    ignored = []
    rows, errors = _rows('Granville\nN°;Nom;Buts;Tirs\n5;Ana;2;3\nCherbourg\nN°;Nom;Tirs;Buts;Taille\n4;Eva;2;1;180\n', ignored=ignored)
    assert rows[('B', '4')] == {'buts': 1, 'tirs': 2} and errors == [] and any('Taille' in c for c in ignored)
    rows, errors = _rows('Granville\nN°;Nom;Buts;Tirs\n5;Ana;2;3\nCherbourg\nN°;Nom;Buts;Buts\n4;Eva;2;1\n')
    assert ('B', '4') not in rows and 'colonnes en double' in errors[0]
    rows, errors = _rows('Granville\nN°;Nom;Buts;Tirs\n5;Ana;2;3\n5;Ana;2;3\n')
    assert 'déjà présente' in errors[0]


def test_summed_quarters_are_not_called_unread():
    ignored = []
    rows, _ = _rows('N°;Équipe;Buts Q1;Buts Q2;Buts Q3;Buts Q4\n5;Granville;1;0;1;0\n', ignored=ignored)
    assert rows[('A', '5')] == {'buts': 2} and ignored == []


def _tab(total=True, goals='1;0;1;0', last='2'):
    return 'Statistique;Q1;Q2;Q3;Q4' + ';Total' * total + f'\nButs;{goals}' + f';{last}' * total + '\nTirs;1;1;1;1' + ';4' * total + '\n'


def test_player_tab_with_quarters_and_total():
    from analytics.player_file import as_box
    book = _book(**{'5 Ana': _tab(), '7 Lea': _tab(False)})
    from analytics.app_bridge import _box_sheets_for_questions
    sheets, left = _box_sheets_for_questions('m.xlsx', book, ALIASES)
    assert not left and {k: v for k, v in _rows(sheets[0][1], '5 Ana', file_team='A')[0].items()} == {('A', '5'): {'buts': 2, 'tirs': 4}}
    assert _rows(sheets[1][1], '7 Lea', file_team='A')[0] == {('A', '7'): {'buts': 2, 'tirs': 4}}
    rows, _ = _rows(as_box('5 Ana.csv', _tab()), file_team='A')
    assert rows[('A', '5')] == {'buts': 2, 'tirs': 4}
    assert as_box('5 Ana.csv', _tab(last='3')) is None  # total différent de la somme : rien n'est choisi
    rows, _ = _rows(as_box('5 Ana.csv', 'Statistique;Q1;Q2;Q3;Total\nButs;1;0;1;2\nTirs;1;1;1;4\n'), file_team='A')
    assert rows[('A', '5')] == {'buts': 2, 'tirs': 4}  # un quart manque : le total écrit


def test_one_tab_or_file_per_action_without_time(client):  # noqa: F811
    goals, outs = 'Quart;Équipe;Bonnet\n1;Granville;5\n2;Cherbourg;4\n', 'Quart;Équipe;Bonnet\n1;Granville;7\n'
    for files in ([('m.xlsx', _book(Buts=goals, Exclusions=outs))], [('buts.csv', goals), ('exclusions.csv', outs)]):
        found, page = _import(client, files)
        assert {k: v[0] for k, v in _players(found).items()} == {('A', '5'): '1', ('A', '7'): '0', ('B', '4'): '1'} and 'aucune datée' in page
        assert found['teams']['A']['buts'] == found['teams']['B']['buts'] == 1


@pytest.mark.parametrize('label, text', [('buts.csv', 'N°;Nom;Équipe\n5;Ana;Granville\n'), ('liste.csv', 'N°;Nom;Équipe\n5;Ana;Granville\n5;Ana;Granville\n')])
def test_a_list_of_scorers_is_never_a_roster(label, text):
    assert roster_sheet.read(label, text, ALIASES) is None


def test_two_journals_side_by_side(client):  # noqa: F811
    timed = 'Granville;;;;;Cherbourg;;;\nQuart;Chrono;Bonnet;Action;;Quart;Chrono;Bonnet;Action\n1;7:00;5;But;;1;6:30;4;But\n1;5:00;7;Exclusion;;;;;\n'
    for files in ([('z.csv', timed)], [('m.xlsx', _book(Match=timed))]):
        lines = _import(client, files)[0]['actions'].strip().split('\n')[1:]
        assert [tuple(x.split(',')[:5]) for x in lines] == [('1', '7:00', 'A', '5', 'tir'), ('1', '5:00', 'A', '7', 'exclusion'), ('1', '6:30', 'B', '4', 'tir')]
    untimed = 'Granville;;;Cherbourg;;\nQuart;Bonnet;Action;Quart;Bonnet;Action\n1;5;But;1;4;But\n2;5;But;;;\n'
    assert {k: v[0] for k, v in _players(_import(client, [('z.csv', untimed)])[0]).items()} == {('A', '5'): '2', ('B', '4'): '1'}
    found, _ = _import(client, [('z.csv', timed.replace('Cherbourg', 'Lille'))])
    assert found is None  # une des deux équipes inconnue : rien n'est attribué


def test_second_untitled_table_under_a_declared_team_is_said():
    text, warnings = 'N°;Nom;Buts;Tirs\n5;Ana;2;3\n\nN°;Nom;Buts;Tirs\n4;Eva;1;2\n', []
    _rows(text, file_team='A', warnings=warnings)
    assert 'un autre tableau commence sans titre' in ' '.join(warnings)
    warnings = []
    _rows('Granville\n' + text.replace('\n\n', '\nCherbourg\n'), warnings=warnings)
    assert not warnings
