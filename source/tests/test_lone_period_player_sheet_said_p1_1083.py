"""P1-1083 : UNE feuille par joueuse nommée comme une période (« Q1.csv », « MT1.csv »), importée seule ou ajoutée une par une : avant, lue comme
les totaux du match sans un mot, et les quarts ajoutés ensuite refusés « valeurs différentes » sans dire quoi faire. Rien n'est deviné ni
additionné (l'import des quatre ensemble reste la seule somme) : le point à vérifier dit comment faire."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

Q = {1: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;1;2\nLille;4;0;1\n', 2: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;2;3\nLille;4;1;1\n',
     3: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;0;1\nLille;4;1;2\n', 4: 'Equipe;Bonnet;Buts;Tirs\nGranville;5;1;1\nLille;4;0;0\n'}
SAID = "affichée seule (ses totaux ne sont pas ceux du match entier)"  # P2-2380 : avant « lue comme les totaux du MATCH », contraire au rapport


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p11083-{uuid.uuid4().hex[:10]}@example.com", "password": "password123"})
    return client


def _new(client, files):
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:400]
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _import(client, mid, name, mode):
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": mode}, files=[("files", (name, Q[int(name[-5])].encode() if name[0] == 'Q' else
                                                                                                  Q[1].encode(), "text/csv"))],
                    headers={"accept": "application/json"})
    assert r.status_code == 200, r.text[:400]
    return r.json()


def test_lone_quarter_sheet_and_added_quarters_are_said():
    client = _client()
    mid = _new(client, [('Q1.csv', Q[1])])
    assert any(SAID in w and 'Q1.csv' in w for w in _import(client, mid, 'Q1.csv', 'remplacer')['points_a_verifier_feuille'])
    added = _import(client, mid, 'Q2.csv', 'ajouter')
    assert any(SAID in w and 'Q2.csv' in w and 'Remplacer' in w for w in added['points_a_verifier_feuille'])


def test_lone_half_sheet_is_said():
    client = _client()
    mid = _new(client, [('Q1.csv', Q[1])])
    assert any(SAID in w and 'MT1.csv' in w and 'mi-temps' in w for w in _import(client, mid, 'MT1.csv', 'remplacer')['points_a_verifier_feuille'])


def test_four_quarters_together_are_summed_without_this_note():
    client = _client()
    mid = _new(client, [('Q1.csv', Q[1])])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, files=[("files", (f'Q{q}.csv', Q[q].encode(), "text/csv")) for q in Q],
                    headers={"accept": "application/json"})
    assert r.status_code == 200 and not any(SAID in w for w in r.json()['points_a_verifier_feuille'])
