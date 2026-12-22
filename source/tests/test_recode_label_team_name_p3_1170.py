"""P3-1170 : liens « Coder à la main » des lignes rejetées : le libellé montrait le code interne de l'équipe
(« P1 2:19 A #10 tir rate ») au lieu de son nom ; le lien garde « equipe=A » (pré-remplissage de la page de codage)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue\n1,5:00,Lyon,3,tir,but\n1,4:00,Lyon,10,tir,rate\n"
       "2,3:00,Nice,4,tir,rate\n")


def test_recode_links_show_team_names_not_internal_codes():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31170-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    for url in (r.headers["location"], r.headers["location"].split("?")[0]):
        html = client.get(url).text
        assert "Coder à la main : P1 4:00 Lyon #10 tir rate" in html, url
        assert "Coder à la main : P2 3:00 Nice #4 tir rate" in html, url
        assert " A #10 " not in html and " B #4 " not in html
        assert "equipe=A" in html and "equipe=B" in html


def test_recode_links_without_names_keep_raw_value():
    from types import SimpleNamespace
    from match_stats_routes import _recode_links_html
    html = _recode_links_html(SimpleNamespace(id=1), [{"error": "x", "periode": 1, "chrono": "1:00", "equipe": "A",
                                                       "joueur": "5", "type": "tir", "issue": "rate"}])
    assert "P1 1:00 A #5 tir rate" in html


def test_overlap_between_files_names_the_team():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31170b-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    one = "periode,chrono,equipe,joueur,type,issue,zone\n2,1:45,Lyon,5,tir,but,7m\n"
    two = "periode,chrono,equipe,joueur,type,issue,zone\n2,1:45,LYON,5,tir,but,5m\n"
    r = client.post("/stats/import/new", files=[("files", ("a.csv", one.encode(), "text/csv")),
                                                ("files", ("b.csv", two.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert "même instant que a.csv (P2 01:45, tir Lyon) mais détails différents" in html
    assert "tir A)" not in html


def test_overlap_helper_leaves_other_messages():
    from match_stats_routes import _overlap_team_names
    out = _overlap_team_names(["b.csv, ligne 2 : même instant que a.csv (P1 00:05, exclusion B) mais détails différents",
                               "autre (P1 00:05, tir A)"], ("Lyon", "Nice"))
    assert out == ["b.csv, ligne 2 : même instant que a.csv (P1 00:05, exclusion Nice) mais détails différents",
                   "autre (P1 00:05, tir A)"]
