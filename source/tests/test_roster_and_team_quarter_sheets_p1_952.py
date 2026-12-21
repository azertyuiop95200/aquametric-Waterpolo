"""P1-952 à P1-954 : effectif importé à côté des statistiques, un onglet par équipe et par quart, formules sans résultat enregistré."""
import io

import pytest

from analytics import roster_sheet
from analytics.app_bridge import team_aliases
from tests.test_match_in_several_sheets_p0_944 import _book, _import, _players, client  # noqa: F401

ALIASES = team_aliases('Granville', 'Cherbourg')
ROSTER = 'N°;Nom;Prénom;Équipe\n5;Martin;Ana;Granville\n9;Durand;Lea;Granville\n4;Petit;Eva;Cherbourg\n'
PLAYERS = 'N°;Équipe;Buts;Tirs\n5;Granville;2;3\n4;Cherbourg;1;2\n'
ACTIONS = 'Quart;Chrono;Équipe;Bonnet;Action\n1;7:00;Granville;5;But\n2;6:00;Cherbourg;4;But\n'
A_SHEET, B_SHEET = 'N°;Nom;Buts;Tirs\n5;Ana;2;3\n', 'N°;Nom;Buts;Tirs\n4;Eva;1;2\n'


def _names(found):
    import csv
    rows = csv.DictReader(io.StringIO(found['box'] or found['actions']))
    return {(r['equipe'], r['joueur']): r['nom'] for r in rows}


@pytest.mark.parametrize('text', [
    'Granville;;;Cherbourg;\nN°;Nom;;N°;Nom\n5;Ana;;4;Eva\n', 'Granville\nN°;Nom\n5;Ana\nCherbourg\nN°;Nom\n4;Eva\n', 'Granville\n5 Ana\nCherbourg\n4 - Eva\n',
    'Effectif Granville\nBonnet;Joueuse;Poste\n5;Ana (C);Pointe\nJoueuses de Cherbourg\n4;Eva (GB);Gardienne\n', 'Cap;Player;Team\n5;Ana;Granville\n4;Eva;Cherbourg\n'])
def test_layouts_of_a_roster(text):
    assert roster_sheet.read('effectif.csv', text, ALIASES) == ({('A', '5'): 'Ana', ('B', '4'): 'Eva'}, [])


@pytest.mark.parametrize('text', [PLAYERS, ACTIONS, 'Date;20/12/2026\nLieu;Granville\n', 'Granville;5\nCherbourg;4\n', '1;Dupont\n2;Durand\n', 'Granville\nCherbourg\n'])
def test_other_sheets_are_not_rosters(text):
    assert roster_sheet.read('x.csv', text, ALIASES) is None


def test_roster_never_guesses():
    names, said = roster_sheet.read('effectif.csv', 'N°;Nom\n5;Ana\n', ALIASES)
    assert names == {} and 'sans équipe connue' in said[0]
    names, said = roster_sheet.read('effectif.csv', 'N°;Nom;Équipe\n5;Ana;Granville\n5;Eva;Granville\n', ALIASES)
    assert names == {} and 'deux noms' in said[0]


def test_roster_names_the_players_and_adds_nobody(client):  # noqa: F811
    want = {('A', '5'): 'Ana Martin', ('B', '4'): 'Eva Petit'}
    by_name = ACTIONS.replace('Bonnet', 'Joueuse').replace(';5;', ';Ana Martin;').replace(';4;', ';PETIT Eva;')
    for files in ([('m.xlsx', _book(Effectif=ROSTER, Stats=PLAYERS))], [('effectif.csv', ROSTER), ('s.csv', PLAYERS)], [('m.xlsx', _book(Effectif=ROSTER, Actions=ACTIONS))],
                  [('effectif.csv', ROSTER), ('a.csv', ACTIONS)], [('m.xlsx', _book(Effectif=ROSTER, Actions=by_name))]):
        found, page = _import(client, files)
        assert _names(found) == want and 'seulement pour nommer' in page and 'feuille ignorée' not in page
    found, _ = _import(client, [('effectif.csv', ROSTER), ('a.csv', ACTIONS.replace('Action', 'Action;Nom').replace('But', 'But;Zoé'))])
    assert set(_names(found).values()) == {'Zoé'}  # un nom écrit dans les actions prime
    found, why = _import(client, [('effectif.csv', ROSTER)])
    assert found is None and 'Effectif seul' in why


def _tabs(fmt, numbers, teams=('Granville', 'Cherbourg')):
    return {fmt.format(e=e, q=q): A_SHEET if e == 'Granville' else B_SHEET for e in teams for q in numbers}


def test_one_sheet_per_team_and_quarter_or_half(client):  # noqa: F811
    for fmt in ('{e} Q{q}', 'QT{q} - {e}'):
        assert _players(_import(client, [('m.xlsx', _book(**_tabs(fmt, (1, 2, 3, 4))))])[0]) == {('A', '5'): ('8', '12'), ('B', '4'): ('4', '8')}
    halves = {('A', '5'): ('4', '6'), ('B', '4'): ('2', '4')}
    assert _players(_import(client, [('m.xlsx', _book(**_tabs('{e} MT{q}', (1, 2))))])[0]) == halves
    assert _players(_import(client, [(f'{n}.csv', t) for n, t in _tabs('{e}_MT{q}', (1, 2)).items()])[0]) == halves
    found, why = _import(client, [('m.xlsx', _book(**{**_tabs('{e} Q{q}', (1, 2, 3, 4), ['Granville']), **_tabs('{e} Q{q}', (1, 2, 3), ['Cherbourg'])}))])
    assert found is None and 'quatre périodes' in why  # un quart manque à une équipe : rien n'est additionné


def test_files_per_team_and_quarter_ask_for_the_period(client):  # noqa: F811
    files = [(f'{n}.csv', t) for n, t in _tabs('{e}_Q{q}', (1, 2, 3, 4)).items()]
    found, why = _import(client, files)
    assert found is None and 'déclarer la période' in why

    def ask(items):
        return client.post('/stats/import/preview', data={'team_name': 'Granville', 'opponent': 'Cherbourg'}, files=[
            ('files', (n, t if isinstance(t, bytes) else t.encode(), 'application/octet-stream')) for n, t in items]).json()
    asked = ask(files)
    assert asked['periode_a_preciser'] == [n for n, _ in files] and asked['equipe_a_preciser'] == []
    assert ask([('m.xlsx', _book(**_tabs('{e} Q{q}', (1, 2, 3, 4))))])['equipe_a_preciser'] == []
    assert ask([('Granville_Q1.csv', A_SHEET)])['equipe_a_preciser'] == ['Granville_Q1.csv']


def test_formula_without_saved_result_is_said(client):  # noqa: F811
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    for row in (['N°', 'Équipe', 'Buts', 'Tirs'], [5, 'Granville', '=1+1', 3], [4, 'Cherbourg', 1, 2]):
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    found, page = _import(client, [('f.xlsx', out.getvalue())])
    assert _players(found)['A', '5'] == ('', '3') and '1 formule sans résultat enregistré (C2)' in page
