"""P1-384 : deux fichiers d'un même match codés chacun avec « A = notre équipe » : les mêmes actions portent des
équipes opposées. Avant, aucun doublon n'était reconnu et tout était compté deux fois, sans aucun signalement."""
import os
import uuid

from analytics.app_bridge import merge_csv_files

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'
EV = [(1, '7:00', 'A', 5, 'tir', 'but'), (1, '6:00', 'B', 4, 'tir', 'arret'), (2, '5:00', 'A', 7, 'exclusion', ''),
      (3, '4:00', 'B', 2, 'tir', 'but'), (4, '1:00', 'A', 5, 'tir', 'but')]


def _csv(events, swap=False):
    flip = {'A': 'B', 'B': 'A'}
    return H + ''.join(f'{p},{c},{flip[t] if swap else t},{b},{a},{i}\n' for p, c, t, b, a, i in events)


def _conflicts(files):
    conflicts = []
    merge_csv_files(files, conflicts=conflicts)
    return conflicts


def test_files_with_swapped_teams_are_flagged_first():
    conflicts = _conflicts([('lyon.csv', _csv(EV)), ('nice.csv', _csv(EV, swap=True))])
    assert conflicts and conflicts[0].startswith('équipes A / B probablement inversées entre « lyon.csv » et « nice.csv »')
    assert '5 actions' in conflicts[0] and 'comptées deux fois' in conflicts[0]


def test_rows_are_kept_not_silently_flipped():
    text = merge_csv_files([('lyon.csv', _csv(EV)), ('nice.csv', _csv(EV, swap=True))], conflicts=[])[0]
    assert len(text.strip().splitlines()) == 1 + 2 * len(EV)  # rien n'est inversé ni retiré d'office


def test_one_file_per_team_with_a_coincidence_is_not_flagged():
    a_only = [e for e in EV if e[2] == 'A'] + [(2, '3:00', 'A', 9, 'exclusion', '')]
    b_only = [e for e in EV if e[2] == 'B'] + [(2, '3:00', 'B', 9, 'exclusion', ''), (3, '2:00', 'B', 1, 'tir', 'poteau')]
    assert not any('inversées' in c for c in _conflicts([('lyon.csv', _csv(a_only)), ('nice.csv', _csv(b_only))]))


def test_identical_and_half_overlapping_files_are_not_flagged():
    assert not any('inversées' in c for c in _conflicts([('a.csv', _csv(EV)), ('b.csv', _csv(EV))]))
    assert not any('inversées' in c for c in _conflicts([('a.csv', _csv(EV)), ('b.csv', _csv(EV[:3]))]))


def test_import_page_lists_the_swap_check():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p1384-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("lyon.csv", _csv(EV).encode(), "text/csv")),
                                                ("files", ("nice.csv", _csv(EV, swap=True).encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert 'probablement inversées entre « lyon.csv » et « nice.csv »' in html
