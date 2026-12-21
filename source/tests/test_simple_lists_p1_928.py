"""P1-928 à P1-931 : listes de buts, quart et chrono dans la même case, grilles à croix sans temps, une colonne par équipe sans temps."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score
from analytics.app_bridge import import_questions, merge_csv_files, team_aliases
from analytics.journal_layout import marks_to_actions, split_period_clock
from analytics.untimed_journal import read

ALIASES = team_aliases('Granville', 'Cherbourg')


def _events(text, **kw):
    out = merge_csv_files([('j.csv', text)], aliases=ALIASES, **kw)
    return [(r['periode'], r['chrono'], r['equipe'], r['joueur'], r['type'], r['issue']) for r in out[1]], out[2]


def test_list_of_goals():
    assert _events('Quart;Chrono;Score;Équipe;Buteuse\n1;7:30;1-0;Granville;5\n1;5:30;1-1;Cherbourg;4\n1;5:00;;Cherbourg;\n')[0] == [
        (1, 450.0, 'A', '5', 'tir', 'but'), (1, 330.0, 'B', '4', 'tir', 'but')]
    written = _events('Quart;Chrono;Équipe;Buteuse;Action\n1;7:30;Granville;5;Tir arrêté\n')[0]
    assert written == [(1, 450.0, 'A', '5', 'tir', 'arret')]
    rows, _ = box_score.parse_files([('t.csv', 'Équipe;Buteuse;Buts\nGranville;5;3\nCherbourg;4;1\n')], ALIASES)
    assert [(r['equipe'], r['joueur'], r['buts']) for r in rows] == [('A', '5', 3), ('B', '4', 1)]


@pytest.mark.parametrize('one, two', [('Q1 7:30', 'Q2 5:00'), ('1 - 7:30', '2 - 5:00'), ("1er quart 7'30", "2e quart 5'00"), ('P1/7:30', 'P2/5:00')])
def test_quarter_and_clock_in_one_cell(one, two):
    text = f'Chrono;Équipe;Bonnet;Action\n{one};Granville;5;But\n{two};Cherbourg;4;Exclusion\n'
    assert _events(text) == ([(1, 450.0, 'A', '5', 'tir', 'but'), (2, 300.0, 'B', '4', 'exclusion', '')], [])


def test_unknown_time_header_still_asks():
    text = 'Moment;Équipe;Bonnet;Action\nQ1 7:30;Granville;5;But\n'
    assert import_questions([('j.csv', text)], ALIASES, check_team=True)['temps'] == ['j.csv'] and read([('j.csv', text)], ALIASES) is None
    assert _events(text, time_column='temps_ecoule')[0] == [(1, 30.0, 'A', '5', 'tir', 'but')]


@pytest.mark.parametrize('text', ['Quart;Chrono;Équipe;Action\n1;7:30;A;But\n', 'Chrono;Équipe;Bonnet;Action\nQ1 7:30;A;5;But\n5:00;A;5;But\n',
                                  'Chrono;Équipe;Bonnet;Action\n12:30;A;5;But\n'])
def test_other_clocks_are_left_alone(text):
    assert split_period_clock(text) == text


def test_grid_of_crosses_without_time():
    text = 'Quart;Équipe;Bonnet;But;Tir arrêté;Exclusion;Perte\n1;Granville;5;x;;;x\n1;Cherbourg;4;;x;;\n2;Granville;5;;;x;\n'
    found = read([('g.csv', marks_to_actions(text))], ALIASES)
    assert found['actions'] == 4 and not found['erreurs']
    assert found['equipes']['A'] | {'buts': 1, 'exclusions': 1, 'pertes': 1} == found['equipes']['A']


@pytest.mark.parametrize('text', ['Équipe;Bonnet;But;Exclusion\nA;5;1;1\n', 'Équipe;Bonnet;But;Exclusion\nA;5;x;2\n', 'Équipe;Bonnet;Tir;But\nA;5;x;x\n',
                                  'Quart;Chrono;Équipe;Bonnet;But;Perte\n1;7:30;A;5;x;\n'])
def test_numbers_and_doubts_are_not_a_grid(text):
    assert marks_to_actions(text) is None


def test_one_column_per_team_without_time():
    for text in ('Quart;Granville;Cherbourg;Action\n1;5;;But\n1;;4;Exclusion\n', 'Quart;Granville;Cherbourg\n1;But 5;\n1;;Exclusion 4\n'):
        found = read([('j.csv', text)], ALIASES)
        assert found['equipes']['A']['buts'] == 1 and found['equipes']['B']['exclusions'] == 1


@pytest.mark.parametrize('other, score, said', [
    ('Équipe;Bonnet;Buts\nGranville;5;1\nGranville;7;2\nCherbourg;4;1\n', '3 – 1', 'journal sans temps'),
    ('Équipe;Buts\nGranville;3\nCherbourg;1\n', '3 – 1', 'différent des buts du journal')])
def test_untimed_journal_beside_totals(other, score, said):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "I", "email": f"{uuid.uuid4().hex}@example.com", "password": "password123"})
    journal = 'Équipe;Bonnet;Action\nGranville;5;But\nCherbourg;4;But\n'
    r = client.post("/stats/import/new", data={"team_name": "Granville", "opponent": "Cherbourg", "match_date": "2026-12-20"},
                    files=[("files", ("j.csv", journal.encode(), "text/csv")), ("files", ("t.csv", other.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert score in page and said in page


MATCHES = 'Date;Adversaire;Quart;{c}Équipe;Bonnet;Action\n20/12;Cherbourg;1;{x}Granville;5;But\n20/12;Cherbourg;4;{x}Granville;5;But\n27/12;Lille;1;{x}Granville;5;But\n'


def test_several_matches_in_one_file_are_never_added_up():
    timed = MATCHES.format(c='Chrono;', x='7:30;')
    rows, errors = _events(timed)
    assert rows == [] and 'plusieurs matchs' in errors[0] and '20/12, 27/12' in errors[0]
    found = read([('j.csv', MATCHES.format(c='', x=''))], ALIASES)
    assert found['actions'] == 0 and 'plusieurs matchs' in found['erreurs'][0]


@pytest.mark.parametrize('text', [
    'Date;Quart;Chrono;Équipe;Bonnet;Action\n20/12;1;7:30;A;5;But\n20/12;2;7:30;A;5;But\n',
    'Date;Quart;Chrono;Équipe;Bonnet;Action\n20/12 20:01;1;7:30;A;5;But\n20/12 20:02;1;7:10;A;5;But\n',
    'Adversaire;Quart;Chrono;Équipe;Bonnet;Action\nLéa;1;7:30;A;5;But\nEva;1;7:10;A;5;But\nLéa;2;7:10;A;5;But\n'])
def test_one_match_with_a_date_or_an_opposing_player(text):
    assert len(_events(text)[0]) >= 2


def test_count_column_and_season_totals():
    found = read([('j.csv', 'Équipe;Bonnet;Action;Nombre\nGranville;5;But;3\nGranville;5;Perte;2\nCherbourg;4;But;1\nCherbourg;4;Perte;0\n')], ALIASES)
    assert (found['actions'], found['equipes']['A']['buts'], found['equipes']['B']['buts']) == (6, 3, 1)
    spanish = read([('j.csv', 'Equipo;Gorro;Nombre;Acción\nGranville;5;Ana;Gol\n')], ALIASES)
    assert spanish['actions'] == 1 and 'Ana' in spanish['joueuses']
    rows, errors = box_score.parse_files([('s.csv', 'Joueuse;Matchs;Buts\nAna;10;23\n')], ALIASES, file_team='A')
    assert rows == [] and 'SAISON' in errors[0]
    assert box_score.parse_files([('s.csv', 'Joueuse;Matchs;Buts\nAna;1;3\n')], ALIASES, file_team='A')[0]


def test_totals_by_half_are_added_up():
    warnings = []
    text = 'Équipe;Bonnet;Mi-temps;Buts;Tirs\nGranville;5;1;2;3\nGranville;5;2;1;\nGranville;7;2e;1;4\n'
    rows, errors = box_score.parse_files([('s.csv', text)], ALIASES, warnings=warnings)
    assert not errors and [(r['joueur'], r.get('buts'), r.get('tirs')) for r in rows] == [('5', 3, None), ('7', 1, 4)]
    assert any('deux mi-temps' in w for w in warnings)
    combined = 'Équipe;Bonnet;Mi-temps;Buts/Tirs\nGranville;5;1;2/3\nGranville;5;2;1/4\n'
    assert [(r['buts'], r['tirs']) for r in box_score.parse_files([('s.csv', combined)], ALIASES)[0]] == [(3, 7)]


def test_totals_of_several_matches_are_refused():
    rows, errors = box_score.parse_files([('s.csv', 'Adversaire;Équipe;Bonnet;Buts\nCherbourg;Granville;5;3\nLille;Granville;5;2\n')], ALIASES)
    assert rows == [] and 'plusieurs matchs' in errors[0] and 'Cherbourg, Lille' in errors[0]
    assert len(box_score.parse_files([('s.csv', 'Adversaire;Équipe;Bonnet;Buts\nCherbourg;Granville;5;3\nCherbourg;Granville;7;2\n')], ALIASES)[0]) == 2
