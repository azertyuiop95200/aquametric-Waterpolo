"""P3-721 : match sans codage, sans événement vérifié ni feuille de totaux -> le README 07_statistiques du .zip disait
« le rapport repose sur aucune donnée » (négation manquante). Il dit désormais « ne repose sur aucune donnée »."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def test_export_readme_says_report_rests_on_no_data():
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3721-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    created = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": "Test",
                                                        "video_url": "https://youtu.be/Guo_UU282pI"},
                          follow_redirects=False)
    assert created.status_code == 303
    mid = int(created.headers["location"].split("/matches/")[1].split("/")[0])
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    readme = next(z.read(n).decode() for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
    assert "le rapport ne repose sur aucune donnée (toutes les statistiques non mesurées)." in readme
    assert "le rapport repose sur aucune donnée" not in readme
