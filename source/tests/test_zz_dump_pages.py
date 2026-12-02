import base64, gzip, os, sys, uuid
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
from fastapi.testclient import TestClient
from main import app


def _dump(name, html):
    data = base64.b64encode(gzip.compress(html.encode("utf-8"))).decode()
    for i in range(0, len(data), 3000):
        print(f"DUMP|{name}|{i}|{data[i:i+3000]}")



def test_dump_pages():
    c = TestClient(app)
    email = f"ux-{uuid.uuid4().hex[:8]}@example.com"
    c.post("/register", data={"name": "UX", "email": email, "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s\n" + "".join(
        f"{p},{7 - k}:00,{'A' if k % 2 else 'B'},{k + 2},tir,{'but' if k % 3 == 0 else 'arret'},jeu_place,4,10,,\n"
        for p in range(1, 5) for k in range(6))
    r = c.post("/stats/import/new", data={"team_name": "Nice", "category": "Women", "opponent": "Lille"},
               files={"files": ("m.csv", csv.encode(), "text/csv")}, follow_redirects=False)
    sid = int(r.headers["location"].split("/")[2])
    r = c.post("/analysis/url/create", data={"team_name": "Nice", "opponent": "Rouen",
                                             "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}, follow_redirects=False)
    yid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    for name, path in [("dashboard", "/dashboard"), ("matches", "/matches"), ("new", "/matches/new"),
                       ("detail_yt", f"/matches/{yid}"), ("result_yt", f"/matches/{yid}/analysis/result"),
                       ("detail_stats", f"/matches/{sid}"), ("result_stats", f"/matches/{sid}/analysis/result"),
                       ("stats", f"/matches/{sid}/statistiques"), ("codage", f"/matches/{sid}/codage"),
                       ("suivi", f"/matches/{yid}/suivi"), ("history", "/analysis-history"), ("myteam", "/my-team")]:
        resp = c.get(path)
        _dump(f"{name}_{resp.status_code}", resp.text)
    assert False, "dump volontaire"
