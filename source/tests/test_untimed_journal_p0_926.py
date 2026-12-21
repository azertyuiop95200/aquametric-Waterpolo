"""P0-926 : journal d'actions sans aucun temps : actions comptées (joueuses, équipes, score par quart), jamais datées."""
import csv
import io
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import import_questions, team_aliases
from analytics.untimed_journal import read

ALIASES = team_aliases('Granville', 'Cherbourg')
HEAD = 'Quart;Équipe;Bonnet;Action\n'
FULL = (HEAD + '1;Granville;5;But\n1;Granville;7;Passe décisive\n1;Cherbourg;4;Exclusion\n1;Granville;5;Exclusion provoquée\n2;Granville;7;Tir arrêté\n'
        '2;Cherbourg;1;Arrêt\n3;Cherbourg;4;But\n4;Granville;;But\n4;Granville;5;Perte de balle\n4;Granville;5;Bidule\n')


def _players(found):
    return {(r['equipe'], r['joueuse']): r for r in csv.DictReader(io.StringIO(found['joueuses']))}


def test_counts_without_any_time():
    found = read([('j.csv', FULL)], ALIASES)
    p = _players(found)
    assert (p['A', '5']['buts'], p['A', '5']['exclusions_provoquees'], p['A', '5']['pertes']) == ('1', '1', '1')
    assert (p['A', '7']['passes_decisives'], p['A', '7']['tirs'], p['B', '1']['gardienne_arrets']) == ('1', '1', '1')
    assert (p['B', '4']['exclusions_commises'], p['B', '4']['buts']) == ('1', '1')
    assert found['equipes']['A'] | {'buts': 2, 'tirs': 3, 'pertes': 1} == found['equipes']['A']  # l'arrêt n'ajoute pas de tir
    assert found['equipes']['periodes'] == {1: {'A': 1, 'B': 0}, 2: {'A': 0, 'B': 0}, 3: {'A': 0, 'B': 1}, 4: {'A': 1, 'B': 0}}
    assert len(found['erreurs']) == 1 and 'ligne 11' in found['erreurs'][0] and 'bidule' in found['erreurs'][0]
    assert 'aucune datée' in found['notes'][0] and '1 but sans joueuse' in found['notes'][-1]
    assert not {'minutes', 'plus_moins', 'gardienne_buts_encaisses'} & set(p['A', '5'])


def test_possible_double_is_said_not_merged():
    found = read([('j.csv', HEAD + '1;Granville;7;Tir arrêté\n1;Granville;5;Perte\n1;Cherbourg;1;Arrêt\n1;Cherbourg;4;Perte\n')], ALIASES)
    assert found['equipes']['A']['tirs'] == 2 and any('à vérifier' in n for n in found['notes'])


def test_quarter_lines_files_and_missing_quarter():
    lines = read([('j.csv', 'Quart 1\nÉquipe;Bonnet;Action\nGranville;5;But\nQuart 2\nCherbourg;4;But\n')], ALIASES)
    assert (lines['equipes']['A']['buts'], lines['equipes']['B']['buts']) == (1, 1) and 'periodes' not in lines['equipes']
    files = read([(f'Q{q}.csv', 'Équipe;Bonnet;Action\nGranville;5;But\nCherbourg;4;But\n') for q in range(1, 5)], ALIASES)
    assert _players(files)['A', '5']['buts'] == '4' and files['equipes']['periodes'][4] == {'A': 1, 'B': 1}
    bare = read([('j.csv', 'Équipe;Bonnet;Action\nGranville;5;But\nCherbourg;4;But\n')], ALIASES)
    assert 'periodes' not in bare['equipes'] and not any(h.startswith('fautes_perso_p') for h in _players(bare)['A', '5'])


def test_one_team_only_gives_no_score():
    found = read([('j.csv', 'Bonnet;Action\n5;But\n7;Tir raté\n')], ALIASES, 'A')
    assert found['equipes'] is None and _players(found)['A', '5']['buts'] == '1'
    assert import_questions([('j.csv', 'Bonnet;Action\n5;But\n'.encode())], ALIASES, check_team=True)['equipe'] == ['j.csv']


@pytest.mark.parametrize('text', [
    'Quart;Temps;Équipe;Bonnet;Action\n1;3:20;Granville;5;But\n', 'Minute;Équipe;Bonnet;Action\n3;Granville;5;But\n',
    'Quart;Chrono;Équipe;Bonnet;Action\n1;3:20;Granville;5;But\n', 'Équipe;Bonnet;Action\nGranville;5;But\nQuart 2\nGranville;5;But\n',
    'Équipe;Buts\nGranville;5\nCherbourg;4\n'])
def test_other_files_keep_their_own_way(text):
    assert read([('j.csv', text)], ALIASES) is None


def test_import_page_score_includes_goals_without_player():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "I", "email": f"{uuid.uuid4().hex}@example.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "Granville", "opponent": "Cherbourg", "match_date": "2026-12-20"},
                    files=[("files", ("j.csv", FULL.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "2 – 1" in page and "1 – 1</" not in page and "journal sans temps" in page and "P4 1 – 0" in page
    assert "2 – 1" in client.get("/matches").text
