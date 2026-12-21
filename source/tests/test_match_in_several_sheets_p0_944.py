"""P0-944 à P1-947 : un seul match en plusieurs feuilles (mi-temps, quarts, onglets d'un classeur) : ni tronqué, ni refusé, ni compté deux fois sans le dire."""
import io
import os
import re
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import bundle, untimed_journal
from analytics.app_bridge import box_sheets_needing_period, team_aliases

ALIASES = team_aliases('Granville', 'Cherbourg')
PLAYERS = 'Équipe;Bonnet;Buts;Tirs\nGranville;5;2;3\nCherbourg;4;1;2\n'
TEAMS = 'Statistique;Granville;Cherbourg\nButs;2;1\nTirs;5;4\n'
ACTIONS = 'Quart;Chrono;Équipe;Bonnet;Action\n1;7:00;Granville;5;But\n2;6:00;Cherbourg;4;But\n'
INFOS = 'Date;20/12/2026\nLieu;Granville\nArbitre;M. X\n'


def _book(**sheets):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, text in sheets.items():
        sheet = book.create_sheet(name)
        for line in text.strip().split('\n'):
            sheet.append([int(c) if c.isdecimal() else c for c in line.split(';')])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture(scope='module')
def client():
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "I", "email": f"{uuid.uuid4().hex}@example.com", "password": "password123"})
    return c


def _import(client, files):
    """(match, réponse JSON) ou (None, raison du refus)."""
    r = client.post("/stats/import/new", data={"team_name": "Granville", "opponent": "Cherbourg", "match_date": "2026-12-20"}, follow_redirects=False,
                    files=[("files", (n, t if isinstance(t, bytes) else t.encode(), "application/octet-stream")) for n, t in files])
    if r.status_code != 303:
        return None, r.text
    from db import SessionLocal
    from match_stats_routes import _box_score, _coding, _team_sheet
    from models import Match
    with SessionLocal() as db:
        match = db.get(Match, int(re.search(r'/matches/(\d+)', r.headers["location"]).group(1)))
        box, coding = _box_score(db, match.id), _coding(db, match.id)
        return {'box': box.csv_text if box else '', 'actions': coding.csv_text if coding else '', 'teams': _team_sheet(db, match)}, client.get(r.headers["location"]).text


def _players(found):
    import csv
    return {(r['equipe'], r['joueur']): (r['buts'], r['tirs']) for r in csv.DictReader(io.StringIO(found['box']))}


def test_names_of_halves():
    assert bundle.half_pairs(['MT1.csv', 'MT2.csv']) == {'MT1.csv': 1, 'MT2.csv': 2}
    assert bundle.half_pairs(['Granville 1re mi-temps.csv', 'Granville_2e_mi-temps.csv', 'x.csv']) == {'Granville 1re mi-temps.csv': 1, 'Granville_2e_mi-temps.csv': 2}
    assert bundle.half_pairs(['Granville MT1.csv', 'Cherbourg MT2.csv']) == {} == bundle.half_pairs(['MT1.csv']) == bundle.half_pairs(['Q1.csv', 'Q2.csv'])
    assert box_sheets_needing_period([('MT1.csv', PLAYERS.encode()), ('MT2.csv', PLAYERS.replace('2;3', '1;3').encode())], ALIASES) == []


def test_player_sheets_of_both_halves(client):
    second = 'Équipe;Bonnet;Buts;Tirs\nGranville;5;1;3\nCherbourg;4;1;2\nCherbourg;6;1;1\n'
    for files in ([('MT1.csv', PLAYERS), ('MT2.csv', second)], [('m.xlsx', _book(MT1=PLAYERS, MT2=second))]):
        found, page = _import(client, files)
        assert _players(found) == {('A', '5'): ('3', '6'), ('B', '4'): ('2', '4'), ('B', '6'): ('', '')}, page[:300]  # absente en 1re mi-temps : jamais 0 d'office


def test_team_sheets_and_journals_of_both_halves(client):
    for files in ([('MT1.csv', TEAMS), ('MT2.csv', TEAMS)], [('m.xlsx', _book(MT1=TEAMS, MT2=TEAMS))]):
        teams = _import(client, files)[0]['teams']
        assert (teams['A']['buts'], teams['B']['buts'], teams['A']['tirs']) == (4, 2, 10) and not teams.get('periodes')
    for files in ([('MT1.csv', ACTIONS), ('MT2.csv', ACTIONS)], [('m.xlsx', _book(MT1=ACTIONS, MT2=ACTIONS))]):
        lines = _import(client, files)[0]['actions'].strip().split('\n')[1:]
        assert [(x.split(',')[0], x.split(',')[2]) for x in lines] == [('1', 'A'), ('2', 'B'), ('3', 'A'), ('4', 'B')]
    real = ACTIONS.replace('\n1;', '\n3;').replace('\n2;', '\n4;')
    assert bundle.join_halves([('MT1.csv', ACTIONS.encode()), ('MT2.csv', real.encode())], ALIASES)[1][1] == real.encode()


def test_sheets_of_quarters_named_by_their_file(client):
    quarters = [f'Q{q}.csv' for q in (1, 2, 3, 4)]
    found, _ = _import(client, [(n, TEAMS) for n in quarters])
    assert (found['teams']['A']['buts'], len(found['teams']['periodes'])) == (8, 4)
    by_book = _import(client, [('m.xlsx', _book(**{f'Q{q}': PLAYERS for q in (1, 2, 3, 4)}))])[0]
    assert _players(by_book) == {('A', '5'): ('8', '12'), ('B', '4'): ('4', '8')}
    # P1-1001 : fichiers par joueuse nommés Q1 … Q4 additionnés comme les onglets (avant : « une seule feuille du match », période à déclarer)
    assert _players(_import(client, [(n, PLAYERS) for n in quarters])[0]) == {('A', '5'): ('8', '12'), ('B', '4'): ('4', '8')}
    refused, why = _import(client, [(n, TEAMS) for n in quarters[:3]])
    assert refused is None and 'P4 manquante' in why
    assert "un seul quart" in ' '.join(_import(client, [('Q2.csv', TEAMS)])[0]['teams']['verifier'])


def test_workbook_without_dated_actions(client):
    found, page = _import(client, [('m.xlsx', _book(Joueuses=PLAYERS, Bilan=TEAMS, Infos=INFOS))])
    assert _players(found)['A', '5'] == ('2', '3') and found['teams']['B']['buts'] == 1 and 'Infos' in page
    assert _players(_import(client, [('m.xlsx', _book(Joueuses=PLAYERS, Infos=INFOS))])[0])['B', '4'] == ('1', '2')
    assert _import(client, [('m.xlsx', _book(Bilan=TEAMS, Infos=INFOS))])[0]['teams']['A']['buts'] == 2
    untimed = 'Quart;Équipe;Bonnet;Action\n1;Granville;5;But\n1;Cherbourg;4;But\n'
    assert _players(_import(client, [('m.xlsx', _book(Actions=untimed, Infos=INFOS))])[0]) .keys() == {('A', '5'), ('B', '4')}
    notes = _book(F='Granville\n5 Ana : 3 buts, 5 tirs\nCherbourg\n4 Eva : 2 buts, 6 tirs\n')
    assert _players(_import(client, [('n.xlsx', notes)])[0]) == {('A', '5'): ('3', '5'), ('B', '4'): ('2', '6')}


def test_workbook_with_dated_actions_is_left_whole():
    book = _book(Actions=ACTIONS, Joueuses=PLAYERS, Infos=INFOS)
    assert bundle.prepare([('m.xlsx', book)], ALIASES) == [('m.xlsx', book)]
    ambiguous = _book(Actions=ACTIONS.replace('Chrono', 'Temps'), Infos=INFOS)  # sens du temps à déclarer
    assert bundle.prepare([('m.xlsx', ambiguous)], ALIASES) == [('m.xlsx', ambiguous)]


def test_same_match_noted_twice_without_time():
    text = 'Quart;Équipe;Bonnet;Action\n1;Granville;5;But\n1;Cherbourg;4;But\n2;Granville;7;Perte\n'
    assert any('comptées deux fois' in n for n in untimed_journal.read([('a.csv', text), ('b.csv', text)], ALIASES)['notes'])
    other = 'Quart;Équipe;Bonnet;Action\n1;Granville;5;Perte\n1;Cherbourg;4;Exclusion\n'
    bare = 'Équipe;Bonnet;Action\nGranville;5;But\nCherbourg;4;But\n'
    for files in ([('a.csv', text), ('b.csv', other)], [('Q1.csv', bare), ('Q2.csv', bare)]):
        assert not any('deux fois' in n for n in untimed_journal.read(files, ALIASES)['notes'])


def test_player_sheets_of_two_matches_are_refused(client):
    def sheet(shift):
        return 'Équipe;Bonnet;Buts;Tirs\n' + ''.join(f'Granville;{c};{(c + shift) % 4};9\n' for c in range(2, 9)) + 'Cherbourg;4;1;2\n'
    for files in ([('a.csv', sheet(0)), ('b.csv', sheet(1))], [('s.xlsx', _book(**{'Match Cherbourg': sheet(0), 'Match Lille': sheet(1)}))]):
        found, why = _import(client, files)
        assert found is None and 'plusieurs matchs' in why
    one_slip = sheet(0).replace('Granville;2;2;9', 'Granville;2;3;9')
    assert _players(_import(client, [('a.csv', sheet(0)), ('b.csv', one_slip)])[0])['A', '2'] == ('2', '9')
