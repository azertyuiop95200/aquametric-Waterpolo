"""P2-325 : match dont la seule donnée est une feuille de totaux par joueuse. Le tableur « statistiques_equipes.csv »
(construit sur le codage action par action) était entièrement vide et « statistiques_periodes.csv » inventait une ligne
« période 1 » vide par équipe. Ajout d'un tableur « comparatif des équipes d'après la feuille » (route, menu Exporter,
ZIP) ; plus aucune ligne de période sans événement."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import box_score
from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import periods_csv

NAMES = {'A': 'Granville', 'B': 'Rivales'}


def test_box_teams_csv_sums_sheet_and_leaves_absent_columns_empty():
    rows = [{'equipe': 'A', 'joueur': '4', 'buts': 3, 'tirs': 6, 'exclusions': 1},
            {'equipe': 'A', 'joueur': '7', 'buts': 2, 'tirs': 3},
            {'equipe': 'B', 'joueur': '5', 'buts': 1, 'exclusions': 2}]
    lines = box_score.teams_csv(rows, NAMES).splitlines()
    assert lines[0] == 'indicateur,Granville,Rivales'
    assert 'Buts,5,1' in lines
    assert 'Tirs,9,' in lines  # Rivales sans colonne tirs : vide, jamais 0
    assert 'Réussite au tir %,56,' in lines
    assert 'Exclusions commises,1,2' in lines
    assert not any(line.startswith('Min') for line in lines)
    # Une ligne de joueuse sans tirs : réussite non établie (total partiel).
    partial = rows + [{'equipe': 'A', 'joueur': '9', 'buts': 1}]
    assert not any(line.startswith('Réussite') for line in box_score.teams_csv(partial, NAMES).splitlines())
    assert box_score.teams_csv([], NAMES).splitlines() == ['indicateur,Granville,Rivales']


def test_periods_csv_has_no_invented_empty_period_without_events():
    rows, _ = ev.load_events('', period_s=480, overtime_s=None)
    S = ev.compute(rows, Pool.for_category('femmes', None), NAMES)
    assert len(periods_csv(S).splitlines()) == 1  # en-tête seul
    rows, _ = ev.load_events("periode,chrono,equipe,joueur,type,issue\n2,7:30,A,4,tir,but\n", period_s=480,
                             overtime_s=None)
    S = ev.compute(rows, Pool.for_category('femmes', None), NAMES)
    assert len(periods_csv(S).splitlines()) == 3  # avec événements : inchangé (une ligne par équipe)


def test_sheet_only_match_route_menu_and_zip():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2325-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "equipe,bonnet,buts,tirs,exclusions\nA,4,3,6,1\nA,7,2,3,0\nB,5,1,4,2\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert f'/matches/{match_id}/feuille_equipes.csv' in page
    csv_text = client.get(f"/matches/{match_id}/feuille_equipes.csv").text.lstrip('﻿')
    assert 'Buts,5,1' in csv_text and 'Tirs,9,4' in csv_text and 'Exclusions commises,1,2' in csv_text
    periods = client.get(f"/matches/{match_id}/statistiques_periodes.csv").text.lstrip('﻿')
    assert len(periods.splitlines()) == 1
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    names = z.namelist()
    entry = next(n for n in names if n.endswith('07_statistiques/feuille_totaux_equipes.csv'))
    assert 'Buts,5,1' in z.read(entry).decode('utf-8-sig')
    readme = next(n for n in names if n.endswith('07_statistiques/README.txt') or n.endswith('07_statistiques/LISEZMOI.txt'))
    assert 'statistiques_equipes.csv reste vide' in z.read(readme).decode('utf-8-sig')


def test_other_users_cannot_read_box_teams_csv():
    from fastapi.testclient import TestClient
    from main import app
    owner, other = TestClient(app), TestClient(app)
    for c in (owner, other):
        c.post("/register", data={"name": "Coach", "email": f"p2325o-{uuid.uuid4().hex[:10]}@example.com",
                                  "password": "password123"})
    r = owner.post("/stats/import/new", files=[("files", ("f.csv", b"equipe,bonnet,buts\nA,4,3\nB,5,1\n", "text/csv"))],
                   data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    assert other.get(f"/matches/{match_id}/feuille_equipes.csv").status_code in (403, 404)
