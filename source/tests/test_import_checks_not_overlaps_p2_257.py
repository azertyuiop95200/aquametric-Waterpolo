"""P2-257 : le bandeau d'import de /statistiques titrait « 1 recouvrement entre fichiers à vérifier » tout avis sur un
fichier (instant vidéo = début de clip d'un export Sportscode, nom de bonnet contradictoire…), même avec un seul
fichier, et coupait le texte à 200 caractères au milieu d'un mot. Les vrais recouvrements (« même instant que ») restent
comptés à part ; les autres avis sont listés en entier sous « Points à vérifier dans les fichiers »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _inst(i, start, code, labels):
    lab = "".join(f"<label><group>{g}</group><text>{t}</text></label>" for g, t in labels)
    return f"<instance><ID>{i}</ID><start>{start}</start><end>{start + 5}</end><code>{code}</code>{lab}</instance>"


XML = ("<file><ALL_INSTANCES>"
       + _inst(1, 10, "Lyon Shot", [("Period", "1"), ("Clock", "7:10"), ("Player", "4"), ("Outcome", "Goal")])
       + _inst(2, 40, "Nice Shot", [("Period", "1"), ("Clock", "6:20"), ("Player", "9"), ("Outcome", "Saved")])
       + "</ALL_INSTANCES></file>")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2257-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _banner(html):
    part = html[html.index("Import :"):]
    return part[:part.index("</div>")]


def test_clip_notice_is_not_an_overlap_and_is_not_cut():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("match.xml", XML.encode(), "text/xml"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    banner = _banner(client.get(r.headers["location"]).text)
    assert "recouvrement" not in banner
    assert 'id="importChecks"' in banner and "Points à vérifier dans les fichiers" in banner
    assert "DÉBUT de chaque clip" in banner and "en avance d&#x27;autant — à vérifier</li>" in banner


def test_real_overlap_is_still_counted():
    client = _client()
    a = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n"
    b = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,4,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("a.csv", a.encode(), "text/csv")),
                                                ("files", ("b.csv", b.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    banner = _banner(client.get(r.headers["location"]).text)
    assert "1 recouvrement entre fichiers à vérifier" in banner and "b.csv, ligne 2 : même instant que a.csv" in banner
    assert 'id="importChecks"' not in banner
