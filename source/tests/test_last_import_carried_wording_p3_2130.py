"""P3-2130 (sonde 653) : après un import sans rejet (« Ajouter au codage »), le rappel disait « Dernier import (…) :
1 ligne ou fichier rejeté, non compté » alors que la ligne avait été rejetée à l'import PRÉCÉDENT (reprise P2-734)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

FIRST = ("periode,chrono,equipe,joueur,type,issue\n"
         "1,7:00,A,5,tir,but\n1,6:00,A,6,tir,rate\n1,5:00,B,4,tir,arret\n")
SECOND = "periode,chrono,equipe,joueur,type,issue\n2,7:00,A,8,tir,but\n2,6:00,B,9,tir,but\n"


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p32130-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _match_with_append(client):
    r = client.post("/stats/import/new", files=[("files", ("p1.csv", FIRST.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("p2.csv", SECOND.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    return match_id


def test_reminder_says_rejected_at_previous_import():
    client = _client()
    match_id = _match_with_append(client)
    html = client.get(f"/matches/{match_id}/statistiques").text
    part = html[html.index('id="lastImportRejections"'):][:800]
    assert "1 ligne ou fichier rejeté à l&#x27;import précédent, toujours non compté dans ce rapport" in part \
        or "1 ligne ou fichier rejeté à l'import précédent, toujours non compté dans ce rapport" in part, part
    assert "rejeté, non compté" not in part
    res = client.get(f"/matches/{match_id}/analysis/result").text
    seg = res[res.index('id="lastImportRejected"'):][:500]
    assert "rejeté à l&#39;import précédent, toujours non compté" in seg or \
        "rejeté à l'import précédent, toujours non compté" in seg, seg
    from match_stats_routes import _last_import_text
    from db import SessionLocal
    from models import Match
    db = SessionLocal()
    try:
        text = _last_import_text(db.get(Match, match_id))
    finally:
        db.close()
    assert "1 ligne ou fichier rejeté à l'import précédent, toujours non compté dans ce rapport" in text, text


def test_count_text_variants():
    from match_stats_routes import _rejected_count_text
    assert _rejected_count_text({"summary": {"error_count": 2}}, 2) == "2 lignes ou fichiers rejetés, non comptés"
    assert _rejected_count_text({"summary": {"carried_error_count": 1}}, 3) == \
        "3 lignes ou fichiers rejetés, non comptés (dont 1 à l'import précédent)"
    assert _rejected_count_text({"summary": {"carried_error_count": 2}}, 2) == \
        "2 lignes ou fichiers rejetés à l'import précédent, toujours non comptés"
