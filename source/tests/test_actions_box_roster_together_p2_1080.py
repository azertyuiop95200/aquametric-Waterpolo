"""P2-1080 : actions + feuille de totaux par joueuse + effectif (noms) importés ensemble = mêmes statistiques que les actions seules, chaque joueuse
nommée, aucun faux écart « sur la feuille importée ». Essai différentiel (générateur gardé ici) : seul défaut trouvé, une joueuse qui n'apparaît que
comme auteure d'une exclusion ou d'un penalty PROVOQUÉS restait sans le nom de l'effectif (nom de la 2e joueuse lu seulement pour les tirs / passes)."""
import collections
import csv
import io
import os
import random
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import events as ev
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.box_score import compare_with_coding, parse_files

NAMES = {'A': 'Granville', 'B': 'Lille'}
ALIASES = team_aliases(*NAMES.values())
FIRST = ['', 'Ana', 'Léa', 'Zoé', 'Inès', 'Lou', 'Mia', 'Eva', 'Nina', 'Lina', 'Rose', 'Jade', 'Iris', 'Clara']
LAST = {'A': 'Martin', 'B': 'Durand'}
ROSTER = 'Equipe;Bonnet;Nom\n' + ''.join(f'{NAMES[T]};{k};{FIRST[k]} {LAST[T]}\n' for T in 'AB' for k in range(1, 14))
COLS = ['buts','tirs','tirs_cadres','buts_sup','tirs_sup','buts_pen','tirs_pen','buts_ca','tirs_ca','passes_dec','exclusions','excl_provoquees','penalties_concedes','penalties_obtenus','arrets','buts_encaisses','fautes_ord']
HEAD = {'buts':'Buts','tirs':'Tirs','tirs_cadres':'Tirs cadrés','buts_sup':'Buts en supériorité','tirs_sup':'Tirs en supériorité','buts_pen':'Buts sur penalty','tirs_pen':'Penalties tirés','buts_ca':'Buts en contre-attaque','tirs_ca':'Tirs en contre-attaque','passes_dec':'Passes décisives','exclusions':'Exclusions commises','excl_provoquees':'Exclusions provoquées','penalties_concedes':'Penalties concédés','penalties_obtenus':'Penalties obtenus','arrets':'Arrêts','buts_encaisses':'Buts encaissés','fautes_ord':'Fautes ordinaires'}
def gen(seed):
    r=random.Random(seed); ev=[]; keep={'A':'1','B':'1'}
    for p in range(1,5):
        t=478
        while (t:=t-r.randint(5,30))>3:
            T=r.choice('AB'); O='B' if T=='A' else 'A'; pl=str(r.randint(2,13)); mate=str(r.randint(2,13))
            k=r.choices(['tir','exclusion','penalty','faute'],[10,3,1,2])[0]
            if k=='tir':
                sit=r.choices(['jeu_place','superiorite','contre_attaque'],[6,3,2])[0]
                iss=r.choice(['but','arret','hors_cadre','contre','poteau'])
                j2=mate if iss=='but' and mate!=pl and r.random()<.5 else ''
                ev.append((p,t,T,pl,'tir',iss,sit,j2,keep[O]))
            elif k=='exclusion':
                ev.append((p,t,T,pl,'exclusion','','', mate if r.random()<.7 else '',''))
            elif k=='penalty':
                ev.append((p,t,T,pl,'penalty_concede','','',mate,''))
                ev.append((p,t,O,mate,'tir',r.choice(['but','arret','hors_cadre']),'penalty','',keep[T]))
            else:
                ev.append((p,t,T,pl,'faute','','','',''))
    return ev
def truth(ev):
    c=collections.defaultdict(lambda: dict.fromkeys(COLS,0)); O={'A':'B','B':'A'}
    for p,t,T,pl,ty,iss,sit,j2,g in ev:
        if ty=='tir':
            x=c[(T,pl)]; x['tirs']+=1; x['buts']+=iss=='but'; x['tirs_cadres']+=iss in('but','arret')
            s={'superiorite':'sup','penalty':'pen','contre_attaque':'ca'}.get(sit)
            if s: x['tirs_'+s]+=1; x['buts_'+s]+=iss=='but'
            if j2: c[(T,j2)]['passes_dec']+=1
            if g:
                c[(O[T],g)]['arrets' if iss=='arret' else 'buts_encaisses']+= iss in ('arret','but')
        elif ty=='exclusion':
            c[(T,pl)]['exclusions']+=1
            if j2: c[(O[T],j2)]['excl_provoquees']+=1
        elif ty=='penalty_concede':
            c[(T,pl)]['penalties_concedes']+=1; c[(O[T],j2)]['penalties_obtenus']+=1
        elif ty=='faute': c[(T,pl)]['fautes_ord']+=1
    return c
def csv_events(ev):
    return 'periode,chrono,equipe,joueur,type,issue,situation,joueur2,gardienne\n'+''.join(f'{p},{t//60}:{t%60:02d},{T},{pl},{ty},{iss},{sit},{j2},{g}\n' for p,t,T,pl,ty,iss,sit,j2,g in ev)
def box(c):
    return 'Equipe;Bonnet;' + ';'.join(HEAD[k] for k in COLS) + '\n' + ''.join(
        f"{NAMES[T]};{pl};" + ';'.join(str(v[k]) for k in COLS) + '\n' for (T, pl), v in sorted(c.items()))


def _named(text):
    return text.replace(',A,', f',{NAMES["A"]},').replace(',B,', f',{NAMES["B"]},')


@pytest.mark.parametrize('seed', range(40))
def test_consistent_sheet_shows_no_gap(seed):
    match = gen(seed)
    rows, errors = parse_files([('feuille.csv', box(truth(match)))], aliases=ALIASES)
    assert errors == []
    assert compare_with_coding(rows, ev.load_events(csv_events(match))[0], NAMES) == []


def test_provoked_exclusion_and_penalty_get_roster_name():
    text = ('periode,chrono,equipe,joueur,type,issue,joueur2\n1,7:00,Granville,4,exclusion,,6\n1,6:00,Granville,5,penalty_concede,,9\n'
            '1,6:00,Lille,9,tir,arret,\n')
    _csv, rows, errors, _dup = merge_csv_files([('a.csv', text)], aliases=ALIASES, known_names={('B', '6'): 'Mia Durand', ('B', '9'): 'Nina Durand',
                                                                                                ('A', '4'): 'Inès Martin'})
    assert errors == []
    names = ev.compute(rows, None, NAMES)['noms_joueuses']
    assert names[('B', '6')] == 'Mia Durand' and names[('B', '9')] == 'Nina Durand' and names[('A', '4')] == 'Inès Martin'
    assert ('A', '6') not in names and ('A', '9') not in names


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21080-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return client


def _import(client, files):
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": NAMES['A'], "category": "Women", "opponent": NAMES['B']}, follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    players = list(csv.reader(io.StringIO(client.get(f"/matches/{mid}/statistiques_joueuses.csv").text.lstrip('\ufeff'))))
    return players, client.get(f"/matches/{mid}/statistiques_equipes.csv").text, client.get(f"/matches/{mid}/statistiques").text


@pytest.mark.parametrize('seed', [0, 10])  # 10 : Lille 6 seulement « provoqueuse » (exclusion / penalty)
def test_actions_box_and_roster_together_equal_actions_alone(seed):
    match = gen(seed)
    actions = _named(csv_events(match))
    client = _client()
    alone, teams_alone, _ = _import(client, [('actions.csv', actions)])
    players, teams, html = _import(client, [('actions.csv', actions), ('feuille_joueuses.csv', box(truth(match))), ('effectif.csv', ROSTER)])
    i = players[0].index('nom')
    drop = lambda rows: sorted(r[:i] + r[i + 1:] for r in rows)
    assert teams == teams_alone and drop(players) == drop(alone)
    assert [r[:2] for r in players[1:] if not r[i]] == []
    assert 'sur la feuille importée' not in html


def _new(client, files):
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": NAMES['A'], "category": "Women", "opponent": NAMES['B']}, follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _add(client, mid, files):
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"}, files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    headers={"accept": "application/json"})
    assert r.status_code == 200, r.text[:400]


def _players(client, mid):
    return client.get(f"/matches/{mid}/statistiques_joueuses.csv").text


@pytest.mark.parametrize('seed', [0, 10])
def test_p2_1081_import_order_does_not_change_names(seed):
    """P2-1081 : effectif + feuille ajoutés APRÈS les actions, ou importés AVANT : avant, statistiques sans aucun nom (noms gardés pour la feuille seule)."""
    match = gen(seed)
    actions, sheet = _named(csv_events(match)), box(truth(match))
    client = _client()
    together = _players(client, _new(client, [('actions.csv', actions), ('feuille_joueuses.csv', sheet), ('effectif.csv', ROSTER)]))
    assert 'Nina Martin' in together
    after = _new(client, [('actions.csv', actions)])
    _add(client, after, [('feuille_joueuses.csv', sheet), ('effectif.csv', ROSTER)])
    before = _new(client, [('feuille_joueuses.csv', sheet), ('effectif.csv', ROSTER)])
    _add(client, before, [('actions.csv', actions)])
    assert _players(client, after) == together
    assert _players(client, before) == together


def test_p2_1081_name_coding_csv_keeps_written_names():
    from analytics.roster_sheet import name_coding_csv
    text = ('periode,chrono,equipe,joueur,type,issue,joueur2,gardienne,nom,nom_gardienne,nom_joueur2\n'
            '1,7:00,A,4,tir,but,5,1,Ana Écrite,,\n1,6:00,A,6,exclusion,,9,,,,\n')
    names = {('A', '4'): 'Inès Martin', ('A', '5'): 'Lou Martin', ('B', '1'): 'Ana Durand', ('A', '6'): 'Mia Martin', ('B', '9'): 'Nina Durand'}
    rows = list(csv.DictReader(io.StringIO(name_coding_csv(text, names))))
    assert [(r['nom'], r['nom_gardienne'], r['nom_joueur2']) for r in rows] == [('Ana Écrite', 'Ana Durand', 'Lou Martin'), ('Mia Martin', '', 'Nina Durand')]
    assert name_coding_csv(text, {}) == text
