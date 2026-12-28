"""P3-1620 : un but rejeté à l'import (chrono illisible, instant non daté au tableau…) qui suivait une exclusion manquait aux
suites d'exclusion (« Exclusions adverses suivies d'un but : Lyon 0/1 ») sans que la ligne le dise. Son instant est inconnu :
rien n'est compté, la limite est dite à côté du chiffre (section Situations et Points clés)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,7:00,B,5,exclusion,\n1,6:50,A,6,tir,xx\n1,6:00,A,7,tir,arret\n1,5:00,B,4,tir,but\n1,4:00,A,8,tir,but\n"
       "1,zz,A,9,tir,but\n")


def test_report_says_rejected_goal_may_follow_exclusion():
    from analytics.cli import generate_report
    text = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,B,5,exclusion,\n1,6:00,A,7,tir,arret\n"
            "1,5:00,B,4,tir,but\n1,4:00,A,8,tir,but\n")
    html, _ = generate_report(text, team_names=("Lyon", "Nice"), meta={"buts_rejetes": {"A": 1}})
    part = html[html.index('id="apresExclusion"'):]
    part = part[:part.index('</p>')]
    assert "Lyon : 1 exclusion adverse" in part and "1 but rejeté au dernier import (Lyon 1, instant inconnu)" in part, part
    assert "suivie d'un but rejeté" in part
    keys = html[html.index('<section id="cles">'):]
    keys = keys[:keys.index('</section>')]
    assert "Exclusions adverses suivies d'un but" in keys and "1 but rejeté au dernier import" in keys


def test_report_unchanged_without_rejected_goal():
    from analytics.cli import generate_report
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,B,5,exclusion,\n1,6:50,A,6,tir,but\n"
    for meta in (None, {"buts_rejetes": {}}, {"buts_rejetes": {"A": "x"}}, {"buts_rejetes": {"A": 0}}):
        html, _ = generate_report(text, team_names=("Lyon", "Nice"), meta=meta)
        assert "rejeté" not in html


def test_stats_page_end_to_end():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31620-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    html = client.get(f"/matches/{match_id}/statistiques").text
    part = html[html.index('id="apresExclusion"'):]
    part = part[:part.index('</p>')]
    # tir « xx » (issue illisible) : pas un but ; « zz » : but rejeté (chrono illisible)
    assert "1 but rejeté au dernier import (Lyon 1, instant inconnu)" in part, part
