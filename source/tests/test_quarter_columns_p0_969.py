"""P0-969 à P2-972 : nombres par quart-temps dont la statistique est dite par le nom du fichier, l'onglet ou un titre ; une colonne par joueuse nommée ;
classeur à un seul onglet au nom d'une joueuse ; feuille d'une seule équipe."""
import io
import os
import random
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score, bundle, roster_sheet
from analytics.app_bridge import team_aliases
from analytics.player_file import names_in_columns
from analytics.quarter_columns import convert

ALIASES = team_aliases('Granville', 'Cherbourg')
HEAD = 'Équipe;Bonnet;Nom;Q1;Q2;Q3;Q4'
BODY = 'Granville;5;Ana;1;0;2;0{}\nGranville;7;Lea;0;1;;{}\nCherbourg;4;Zoe;1;1;0;0{}\n'


def _sheet(total=None):
    return HEAD + (';Total' if total else '') + '\n' + BODY.format(*[f';{t}' for t in total] if total else ('', '', ''))


def _rows(files, said=None, file_team=None):
    warnings = []
    files = bundle.prepare([(n, t if isinstance(t, bytes) else t.encode()) for n, t in files], ALIASES, said)
    rows, errors = box_score.parse_files([(n, raw.decode()) for n, raw in files], ALIASES, warnings=warnings, file_team=file_team)
    assert errors == []
    return {(r['equipe'], r['joueur']): {k: v for k, v in r.items() if k in box_score.STATS} for r in rows}, warnings


@pytest.mark.parametrize('name, text', [('buts.csv', _sheet()), ('buts.csv', _sheet((3, 1, 2))), ('m.csv', 'Buts\n' + _sheet()), ('m.csv', 'Buts par quart-temps\n' + _sheet((3, 1, 2))),
                                        ('Buts Granville - Cherbourg.csv', _sheet()), ('buts.csv', _sheet().replace(';1;0;2;0', ';x;;xx;'))])
def test_goals_by_quarter_are_added_not_counted_as_one(name, text):
    assert _rows([(name, text)])[0] == {('A', '5'): {'buts': 3}, ('A', '7'): {'buts': 1}, ('B', '4'): {'buts': 2}}  # avant : 1, 1, 1 sans « Total »


@pytest.mark.parametrize('word, stat', [('Exclusions', 'exclusions'), ('Tirs', 'tirs'), ('Pertes de balle', 'pertes'), ('Arrêts', 'arrets'), ('Interceptions', 'interceptions')])
def test_any_statistic_named_by_the_title_or_the_file(word, stat):
    want = {('A', '5'): {stat: 3}, ('A', '7'): {stat: 1}, ('B', '4'): {stat: 2}}
    assert _rows([('m.csv', f'{word}\n{_sheet()}')])[0] == _rows([(f'{word}.csv', _sheet())])[0] == want
    assert roster_sheet.read('m.csv', f'{word}\n{_sheet()}', ALIASES) is None


def test_one_file_per_statistic():
    assert _rows([('buts.csv', _sheet()), ('tirs.csv', _sheet().replace('1;0;2;0', '2;0;3;1'))])[0][('A', '5')] == {'buts': 3, 'tirs': 6}


def test_a_written_total_that_differs_from_the_quarters_is_said():
    said = []
    assert _rows([('buts.csv', _sheet((4, 1, 2)))], said)[0][('A', '5')] == {'buts': 4}
    assert len(said) == 1 and '« Total » 4, mais 3' in said[0]
    named = 'Équipe;Bonnet;Buts Q1;Buts Q2;Buts Q3;Buts Q4;Buts\nA;5;1;0;2;0;4\nB;4;1;1;0;0;2\n'
    rows, warnings = _rows([('m.csv', named)])
    assert rows[('A', '5')] == {'buts': 4} and len(warnings) == 1 and 'buts 4 au total, mais 3' in warnings[0]


def test_nothing_is_guessed():
    said = []
    three = 'Équipe;Bonnet;Nom;Q1;Q2;Q3\nGranville;5;Ana;1;0;2\nCherbourg;4;Zoe;1;1;0\n'
    assert bundle.prepare([('buts.csv', three.encode())], ALIASES, said) == [('buts.csv', three.encode())] and 'quart 4 absent' in said[0]
    from analytics.untimed_journal import read
    assert read([('buts.csv', three)], ALIASES) is None  # avant : un but par ligne
    assert convert('m.csv', _sheet(), ALIASES) is None and convert('buts et tirs.csv', _sheet(), ALIASES) is None
    assert convert('buts.csv', 'Équipe;Bonnet;Nom;Match\nA;5;Ana;3\n', ALIASES) is None  # numéro du match
    assert convert('buts.csv', _sheet().replace('1;0;2;0', '1;?a;2;0'), ALIASES) is None
    names, notes = roster_sheet.read('m.csv', _sheet(), ALIASES)
    assert names[('A', '5')] == 'Ana' and roster_sheet.UNNAMED in notes[0]


def test_overtime_columns_and_team_in_the_file_name():
    assert _rows([('buts.csv', 'Équipe;Bonnet;Nom;Q1;Q2;Q3;Q4;Prol\nGranville;5;Ana;1;0;2;1;1\n')])[0] == {('A', '5'): {'buts': 5}}
    assert _rows([('Buts Cherbourg.csv', 'Bonnet;Nom;Q1;Q2;Q3;Q4\n5;Ana;1;0;2;1\n')])[0] == {('B', '5'): {'buts': 4}}
    blocks = 'Granville\nBonnet;Nom;Q1;Q2;Q3;Q4\n5;Ana;1;0;0;1\nTotal;;1;0;0;1\nCherbourg\nBonnet;Nom;Q1;Q2;Q3;Q4\n4;Zoe;0;0;0;1\n'
    assert _rows([('Exclusions.csv', blocks)])[0] == {('A', '5'): {'exclusions': 2}, ('B', '4'): {'exclusions': 1}}


def test_random_sheets_give_the_same_totals_in_every_layout():
    for seed in range(40):
        r = random.Random(seed)
        data = {(T, str(c)): [r.randint(0, 3) for _ in range(4)] for T in ('Granville', 'Cherbourg') for c in r.sample(range(1, 14), 6)}
        plain = HEAD + '\n' + ''.join(f'{T};{c};{chr(65 + int(c))}na;{";".join(map(str, q))}\n' for (T, c), q in data.items())
        total = HEAD + ';Total\n' + ''.join(f'{T};{c};{chr(65 + int(c))}na;{";".join(map(str, q))};{sum(q)}\n' for (T, c), q in data.items())
        want = {('AB'[T == 'Cherbourg'], c): {'buts': sum(q)} for (T, c), q in data.items()}
        for name, text in (('buts.csv', plain), ('buts.csv', total), ('x.csv', 'Buts\n' + plain), ('x.csv', 'Buts\n' + total)):
            said = []
            assert _rows([(name, text)], said)[0] == want and said == []


def test_one_column_per_named_player():
    text = 'Statistique;Ana;Léa;Zoé;Total\nButs;3;1;0;4\nTirs;5;2;1;8\n'
    assert _rows([('m.csv', text)], file_team='A')[0] == {('A', 'Ana'): {'buts': 3, 'tirs': 5}, ('A', 'Léa'): {'buts': 1, 'tirs': 2}, ('A', 'Zoé'): {'buts': 0, 'tirs': 1}}
    both = 'Granville\nStat;Ana;Léa;Zoé\nButs;3;1;0\nTirs;5;2;1\nCherbourg\nStat;Eva;Mia;Lou\nButs;2;1;0\nTirs;5;2;1\n'
    assert {k: v['buts'] for k, v in _rows([('m.csv', both)])[0].items()} == {('A', 'Ana'): 3, ('A', 'Léa'): 1, ('A', 'Zoé'): 0, ('B', 'Eva'): 2, ('B', 'Mia'): 1, ('B', 'Lou'): 0}
    for head in ('Stat;Granville;Cherbourg;Écart', 'Stat;Q1;Q2;Q3;Q4', 'Stat;Nous;Eux;Total', 'Stat;Ana;Léa', 'Stat;1er quart;2e quart;Total', 'Stat;Ana;Ana;Zoé'):
        assert names_in_columns(head + '\nButs;3;1;0;0\nTirs;5;2;1;0\n', ALIASES) is None, head


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Q", "email": f"q-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"}, follow_redirects=False)
    return client


def _import(client, files, **form):
    return client.post("/stats/import/new", data={"team_name": "Granville", "opponent": "Cherbourg", **form}, follow_redirects=False,
                       files=[("files", (n, raw if isinstance(raw, bytes) else raw.encode(), "application/octet-stream")) for n, raw in files])


def _book(tabs):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in tabs.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_whole_route_goals_by_quarter_and_unnamed_statistic():
    client = _client()
    report = client.get(_import(client, [('buts.csv', _sheet())]).headers["location"]).text
    assert "4 – 2" in report and "2 – 1" not in report
    assert "Score final Granville 4 – 2 Cherbourg" in report and "buts et score non mesurés" not in report
    refused = _import(client, [('m.csv', _sheet())])
    assert refused.status_code == 400 and 'statistique inconnue' in refused.text and 'Effectif seul' not in refused.text


def test_whole_route_one_team_sheet_says_what_is_missing():
    client = _client()
    page = client.get(_import(client, [('Buts Granville.csv', 'Bonnet;Nom;Q1;Q2;Q3;Q4\n5;Ana;1;0;2;0\n')]).headers["location"]).text
    assert "3 buts pour Granville" in page and "il manque Cherbourg" in page and "buts et score non mesurés" not in page


def test_workbook_with_one_tab_per_statistic_and_single_player_tab():
    client = _client()
    head = ['Équipe', 'Bonnet', 'Nom', 'Q1', 'Q2', 'Q3', 'Q4']
    book = _book({'Buts': [head, ['Granville', 5, 'Ana', 1, 0, 2, 0], ['Cherbourg', 4, 'Zoe', 1, 1, 0, 0]],
                  'Pertes': [head, ['Granville', 5, 'Ana', 1, 0, 1, 1], ['Cherbourg', 4, 'Zoe', 0, 1, 0, 0]]})
    page = client.get(_import(client, [('match.xlsx', book)]).headers["location"])
    assert "3 – 2" in page.text
    lone = _book({'5 Ana': [['Quart', 'Chrono', 'Action'], [1, '7:30', 'But'], [2, '3:00', 'Perte']]})
    page = client.get(_import(client, [('match.xlsx', lone)], equipe_fichiers='A').headers["location"]).text
    assert '#5' in page and 'Ana' in page


def test_two_statistics_stacked_in_one_sheet_are_not_mixed():
    other = HEAD + '\nGranville;9;Eve;1;0;0;1\nCherbourg;4;Zoe;0;0;1;0\n'
    rows, _ = _rows([('m.csv', f'Buts\n{_sheet()}\nExclusions\n{other}')])  # avant : les 2 exclusions de la n° 9 lues comme 2 buts
    assert rows == {('A', '5'): {'buts': 3}, ('A', '7'): {'buts': 1}, ('A', '9'): {'exclusions': 2}, ('B', '4'): {'buts': 2, 'exclusions': 1}}


def test_team_in_the_title_and_side_by_side_blocks():
    want = {('A', '5'): {'buts': 3}, ('B', '4'): {'buts': 2}}
    head = 'Bonnet;Nom;Q1;Q2;Q3;Q4'
    assert _rows([('m.csv', f'Buts Granville\n{head}\n5;Ana;1;0;2;0\nButs Cherbourg\n{head}\n4;Zoe;1;1;0;0\n')])[0] == want
    assert _rows([('buts.csv', f'Granville;;;;;;;Cherbourg;;;;;\n{head};;{head}\n5;Ana;1;0;2;0;;4;Zoe;1;1;0;0\n')])[0] == want


def test_quarter_tabs_with_fractions_are_still_added():
    tabs = {f'Q{q}': [['Équipe', 'Bonnet', 'Buts', 'Arrêts/Tirs'], ['Granville', 5, 1, ''], ['Granville', 1, 0, '2/3'], ['Cherbourg', 4, q % 2, '']] for q in range(1, 5)}
    client = _client()
    assert "Score final Granville 4 – 2 Cherbourg" in client.get(_import(client, [('m.xlsx', _book(tabs))]).headers["location"]).text
