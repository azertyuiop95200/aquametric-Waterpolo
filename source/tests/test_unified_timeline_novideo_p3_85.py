"""P3-85 : la chronologie unifiée d'un match sans aucun instant vidéo (fichiers de stats seuls) affichait une colonne
« Vidéo » remplie de « — » et « Triée par instant vidéo » : la colonne disparaît et l'ordre réel (période, chrono) est dit."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_stats_only_timeline_has_no_video_column():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p385-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n" + "".join(
        f"{p},07:00,A,3,tir,but\n{p},05:00,B,4,tir,arret\n" for p in (1, 2, 3, 4))
    r = client.post("/stats/import/new", files=[("files", ("journal.csv", csv.encode(), "text/csv"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    for url in (f"/matches/{mid}/analysis/report.html", f"/matches/{mid}/analysis/result"):
        html = client.get(url).text
        i = html.index('id="unifiedTimeline"')
        block = html[i:html.index('id="unifiedTimelineOrder"', i) + 200]
        assert "<th>Vidéo</th>" not in block
        assert "ordre du match (période, chrono)" in block and "Triée par instant vidéo" not in block
        assert "<th>Temps de jeu</th>" in block


def test_template_keeps_video_column_when_an_instant_exists():
    from services.unified_timeline import unified_timeline
    ut = unified_timeline(coded=[{"periode": 1, "chrono": "07:00", "equipe": "A", "joueur": "3", "type": "tir",
                                  "issue": "but", "video_s": 12.0},
                                 {"periode": 1, "chrono": "06:00", "equipe": "B", "joueur": "4", "type": "tir",
                                  "issue": "arret", "video_s": None}], names={"A": "Rouen", "B": "Nice"})
    assert ut["untimed"] < ut["total"]  # la colonne « Vidéo » reste affichée (condition des gabarits)
