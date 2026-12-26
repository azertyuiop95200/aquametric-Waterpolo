"""P2-1182 : la page « Coder le match » ne proposait pas la 2e prolongation (sélecteur 1…5 + TAB) et affichait « 5 »
au lieu de « Prol. 1 » ; la correction sur place et le pré-remplissage « Coder à la main » refusaient la période 6.
Les liens « Coder à la main » disaient « P5 2:00 » au lieu de « Prol. 1 2:00 »."""
import os
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def test_period_select_offers_both_overtimes_with_labels():
    sel = SRC[SRC.index('<select id="per"'):SRC.index('</select>', SRC.index('<select id="per"'))]
    assert '<option value="5">Prol. 1</option>' in sel and '<option value="6">Prol. 2</option>' in sel
    assert '<option value="9">TAB</option>' in sel
    assert "const perLab=p=>(+p>=5&&+p<9)?'Prol. '+(+p-4):String(p);" in SRC
    assert "esc(perLab(e.periode))" in SRC
    assert r"if(/^[1-69]$/.test(q.get('periode')||''))" in SRC  # P2-1186 : 9 = TAB


def test_recode_query_and_label_accept_second_overtime():
    from match_stats_routes import _recode_links_html, _recode_query
    assert "periode=6" in _recode_query({"periode": "6", "chrono": "1:30", "error": "x"})
    assert "periode" not in _recode_query({"periode": "7", "error": "x"})

    class M:
        id = 3
    html = _recode_links_html(M(), [{"periode": "5", "chrono": "2:00", "equipe": "A", "type": "tir", "error": "e"}],
                              ("Lyon", "Nice"))
    assert "Coder à la main : Prol. 1 2:00 Lyon tir" in html
    html = _recode_links_html(M(), [{"periode": "OT", "chrono": "2:00", "error": "e"}])
    assert "Coder à la main : POT 2:00" in html  # valeur illisible : écrite telle quelle, jamais devinée


def test_engine_saves_second_overtime_event():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p1182-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'
    r = client.post("/stats/import/new", files=[("files", ("m.csv", (H + '1,7:00,A,5,tir,but\n').encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    mid = r.headers["location"].split("/")[2]
    ev = [{"periode": 1, "chrono": "7:00", "equipe": "A", "joueur": "5", "type": "tir", "issue": "but"},
          {"periode": 6, "chrono": "1:30", "equipe": "B", "joueur": "4", "type": "tir", "issue": "but"}]
    r = client.post(f"/api/matches/{mid}/codage", json={"events": ev, "equipes": ["Lyon", "Nice"]})
    assert r.status_code == 200, r.text
    page = client.get(f"/matches/{mid}/statistiques").text
    assert "Prol. 2" in page


def test_shootout_row_named_and_prefilled_p2_1186():
    """P2-1186 : un tir au but rejeté (période 9) était libellé « Prol. 5 0:00 » ; il est « Tirs au but » et pré-remplit TAB."""
    from match_stats_routes import _recode_links_html, _recode_query

    class M:
        id = 3
    html = _recode_links_html(M(), [{"periode": "9", "chrono": "0:00", "equipe": "B", "joueur": "6", "type": "tir",
                                     "issue": "rate", "error": "e"}], ("Lyon", "Nice"))
    assert "Coder à la main : Tirs au but 0:00 Nice #6 tir rate" in html and "Prol. 5" not in html
    assert "periode=9" in _recode_query({"periode": "9", "error": "x"})
