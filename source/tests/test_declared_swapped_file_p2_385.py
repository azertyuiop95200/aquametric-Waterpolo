"""P2-385 : fichier de stats codé par le staff adverse (« A » = son équipe) déclaré « A / B inversées » à l'import.
Avant, seule la correction à la main du fichier permettait d'éviter les statistiques comptées deux fois (P1-384)."""
import os
import uuid

import pytest

from analytics.app_bridge import merge_csv_files

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'
EV = [(1, '7:00', 'A', 5, 'tir', 'but'), (1, '6:00', 'B', 4, 'tir', 'arret'), (2, '5:00', 'A', 7, 'exclusion', ''),
      (3, '4:00', 'B', 2, 'tir', 'but'), (4, '1:00', 'A', 5, 'tir', 'but')]


def _csv(events, swap=False, header=H, score=False):
    flip = {'A': 'B', 'B': 'A'}
    return header + ''.join(f'{p},{c},{flip[t] if swap else t},{b},{a},{i}' + (',' if score else '') + '\n'
                            for p, c, t, b, a, i in events)


def _goals(text):
    rows = [line.split(',') for line in text.strip().splitlines()]
    head = rows[0]
    team, typ, issue = head.index('equipe'), head.index('type'), head.index('issue')
    return {t: sum(1 for r in rows[1:] if r[team] == t and r[typ] == 'tir' and r[issue] == 'but') for t in 'AB'}


def test_declared_swap_merges_the_two_files_as_duplicates():
    conflicts = []
    text, parsed, errors, duplicates = merge_csv_files(
        [('lyon.csv', _csv(EV)), ('nice.csv', _csv(EV, swap=True))], conflicts=conflicts, swapped_files=['nice.csv'])
    assert duplicates == len(EV)  # sans la déclaration : 0 doublon, tout compté deux fois
    assert _goals(text) == {'A': 2, 'B': 1}
    assert not any('inversées' in c for c in conflicts)


def test_without_declaration_nothing_is_flipped():
    text, parsed, errors, duplicates = merge_csv_files(
        [('lyon.csv', _csv(EV)), ('nice.csv', _csv(EV, swap=True))], conflicts=[])
    assert duplicates == 0 and _goals(text) == {'A': 3, 'B': 3}


def test_team_names_are_never_flipped_and_this_is_said():
    named = _csv(EV).replace(',A,', ',Lyon,').replace(',B,', ',Nice,')
    conflicts = []
    from analytics.app_bridge import team_aliases
    text = merge_csv_files([('noms.csv', named)], conflicts=conflicts, aliases=team_aliases('Lyon', 'Nice'),
                           swapped_files=['noms.csv'])[0]
    assert _goals(text) == {'A': 2, 'B': 1}
    assert any('rien n\'a été inversé' in c for c in conflicts)


def test_running_score_column_is_flipped_with_the_teams():
    header = 'Periode,Chrono,Equipe,Bonnet,Action,Issue,Score\n'
    body = '1,7:00,B,5,tir,but,0-1\n1,5:00,A,4,tir,but,1-1\n2,3:00,B,5,tir,but,1-2\n'
    conflicts = []
    text = merge_csv_files([('adverse.csv', header + body)], conflicts=conflicts, swapped_files=['adverse.csv'])[0]
    assert _goals(text) == {'A': 2, 'B': 1}
    assert not any(c.startswith('colonne score') for c in conflicts)


def test_unknown_file_name_is_refused():
    with pytest.raises(ValueError, match='absent'):
        merge_csv_files([('lyon.csv', _csv(EV))], conflicts=[], swapped_files=['autre.csv'])


def test_route_applies_declared_swap_and_refuses_unknown_name():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p2385-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    files = [("files", ("lyon.csv", _csv(EV).encode(), "text/csv")),
             ("files", ("nice.csv", _csv(EV, swap=True).encode(), "text/csv"))]
    bad = client.post("/stats/import/new", files=files, follow_redirects=False,
                      data={"team_name": "Lyon", "category": "Women", "opponent": "Nice", "fichiers_inverses": "x.csv"})
    assert bad.status_code == 400 and 'absent' in bad.text
    r = client.post("/stats/import/new", files=files, follow_redirects=False,
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice", "fichiers_inverses": "nice.csv"})
    assert r.status_code == 303, r.text
    match_id = r.headers["location"].split("/")[2]
    html = client.get(r.headers["location"]).text
    assert 'probablement inversées' not in html
    j = client.post(f"/matches/{match_id}/codage/import", files=files, headers={"accept": "application/json"},
                    data={"fichiers_inverses": "nice.csv"}).json()
    assert j["evenements"] == len(EV) and j["doublons"] == len(EV) and j["fichiers_inverses"] == ["nice.csv"]


def test_import_forms_offer_the_per_file_swap_boxes():
    root = os.path.join(os.path.dirname(__file__), '..')
    for name in ('match_new.html', 'match_coding.html', 'analysis_result_clean_v2.html'):
        html = open(os.path.join(root, 'templates', name), encoding='utf-8').read()
        assert 'data-swap-target=' in html and 'stats-swap-files.js' in html, name
    js = open(os.path.join(root, 'static', 'stats-swap-files.js'), encoding='utf-8').read()
    assert "cb.name = 'fichiers_inverses'" in js


def test_video_and_stats_form_forwards_the_declared_swap():
    src = open(os.path.join(os.path.dirname(__file__), '..', 'premium_ingest_routes.py'), encoding='utf-8').read()
    assert 'fichiers_inverses=list(fichiers_inverses or [])' in src
