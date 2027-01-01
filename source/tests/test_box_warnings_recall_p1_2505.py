"""P1-2505 (sonde 690) : feuilles de totaux où les mêmes joueuses sont désignées par leur nom seul dans un fichier et par leur
bonnet seul dans l'autre (« si ce sont les mêmes joueuses, elles sont comptées deux fois ») : dit seulement sur la page
d'import ; la page Statistiques rouverte, le rapport exporté et le README n'en disaient plus rien."""
from tests.test_score_column_recall_p1_2502 import _readme


def _client(files):
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "Coach", "email": f"p2505-{uuid.uuid4().hex[:10]}@example.com",
                              "password": "password123"})
    r = c.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
               data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c, int(r.headers["location"].split("/")[2])


F1 = "equipe,nom,buts\nA,Alice,1\nA,Bea,2\nB,Carla,1\n"
F2 = "equipe,bonnet,tirs\nA,4,3\nA,7,4\nB,5,2\n"


def test_noms_seuls_et_bonnets_seuls_rappeles():
    c, mid = _client([("f1.csv", F1), ("f2.csv", F2)])
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="boxWarningsRecall"' in page
    assert "Rouen : 2 joueuses désignées par leur nom seul (f1.csv) et 2 par leur bonnet seul (f2.csv)" in page
    assert c.get(f"/matches/{mid}/statistiques/rapport.html").text.count('id="boxWarningsRecall"') == 1
    line = next(l for l in _readme(c, mid).splitlines() if "notes de lecture et points à vérifier de l'import" in l)
    assert "comptées deux fois" in line and line.endswith(".") and "&#" not in line


def test_rien_pour_une_feuille_sans_remarque():
    c, mid = _client([("f1.csv", "equipe,bonnet,nom,buts\nA,4,Alice,1\nB,5,Carla,1\n")])
    assert 'id="boxWarningsRecall"' not in c.get(f"/matches/{mid}/statistiques").text
    assert "notes de lecture et points à vérifier de l'import" not in _readme(c, mid)
