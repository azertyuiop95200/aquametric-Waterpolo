"""P3-528 : dossier du .zip d'un match « Granville vs Saint-Étienne » nommé « Saint-_tienne » (chaque lettre
accentuée remplacée par « _ »). Les noms restent ASCII (compatibles avec tous les décompresseurs) mais les accents sont
retirés au lieu d'effacer la lettre."""
import os
import uuid
import zipfile
import io

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.analysis_product import _slug, ascii_fold


def test_accented_letters_are_folded_not_erased():
    assert _slug("Saint-Étienne") == "Saint-Etienne"
    assert _slug("Sète / Besançon") == "Sete_Besancon"
    assert _slug("Œuvre Cœur") == "OEuvre_Coeur"  # ligatures non décomposées par Unicode
    assert _slug("") == "match" and _slug("***") == "match"
    assert ascii_fold("Noël Ñandú") == "Noel Nandu"


def test_export_zip_root_keeps_team_letters(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3528-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Saint-Étienne", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "", "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    z = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert names and all(n.startswith(f"AquaMetric_Granville_vs_Saint-Etienne_{match_id}/") for n in names)
