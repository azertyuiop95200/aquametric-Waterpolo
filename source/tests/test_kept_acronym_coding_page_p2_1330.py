"""P2-1330 : page « Coder le match » : sigles de club gardés d'un import précédent (P2-1320) affichés, et chacun effaçable sans
refaire un import ; un autre compte ne peut ni les voir ni les effacer."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

Q1 = 'periode;chrono;LUC;GWP;action;resultat\n1;7:30;7;;tir;but\n1;6:00;;4;tir;but\n'
Q2 = 'periode;chrono;LUC;GWP;action;resultat\n2;5:00;9;;tir;but\n2;4:00;;5;tir;but\n'


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21330-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _files(name, text):
    return [("files", (name, text.encode(), "text/csv"))]


def _match(client):
    team = f"Lille {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=_files("q1.csv", Q1), data={
        "team_name": team, "category": "Women", "opponent": "Granville", "sigles_fichiers": ["LUC=A", "GWP=B"]},
        follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2]), team


def test_kept_acronyms_shown_and_cleared_on_coding_page():
    client = _client()
    mid, team = _match(client)
    page = client.get(f"/matches/{mid}/codage").text
    assert 'id="keptAcronymsCoding"' in page
    assert f"GWP = adversaire (Granville)" in page and f"LUC = notre équipe ({team})" in page, page

    # un autre compte : ni affichage ni effacement
    other = _client()
    assert other.post(f"/matches/{mid}/codage/sigles/effacer", data={"sigle": "LUC"}, follow_redirects=False).status_code == 404

    r = client.post(f"/matches/{mid}/codage/sigles/effacer", data={"sigle": "LUC"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/matches/{mid}/codage"), r.text
    page = client.get(f"/matches/{mid}/codage").text
    assert "LUC = notre équipe" not in page and "GWP = adversaire" in page
    pre = client.post("/stats/import/preview", files=_files("q2.csv", Q2), data={"match_id": str(mid)}).json()
    assert pre["sigles_gardes"] == {"GWP": "B"} and "LUC" in pre["sigle_a_preciser"], pre
    # sigle inconnu : refus explicite, rien d'effacé
    assert client.post(f"/matches/{mid}/codage/sigles/effacer", data={"sigle": "XYZ"}).status_code == 404
    # codage intact
    coded = client.get(f"/api/matches/{mid}/codage").json()
    assert len(coded["events"]) == 2, coded

    # dernier sigle oublié : bloc retiré
    assert client.post(f"/matches/{mid}/codage/sigles/effacer", data={"sigle": "gwp"}, follow_redirects=False).status_code == 303
    assert 'id="keptAcronymsCoding"' not in client.get(f"/matches/{mid}/codage").text
    pre = client.post("/stats/import/preview", files=_files("q2.csv", Q2), data={"match_id": str(mid)}).json()
    assert "sigles_gardes" not in pre and sorted(pre["sigle_a_preciser"]) == ["GWP", "LUC"], pre


def test_no_block_without_kept_acronyms():
    client = _client()
    r = client.post("/stats/import/new", files=_files("q.csv", 'periode;chrono;equipe;bonnet;action\n1;5:00;A;6;but\n'),
                    data={"team_name": f"Nice {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Sète"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    assert 'id="keptAcronymsCoding"' not in client.get(f"/matches/{mid}/codage").text
