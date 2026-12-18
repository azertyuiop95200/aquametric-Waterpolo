"""P1-618 : `07_statistiques/feuille_totaux.csv` (feuille de totaux importée, export ZIP) écrivait tel quel un nom importé
« =1+2 » (formule exécutée à l'ouverture dans Excel) ; l'export est neutralisé et la relecture (`box_score`) retire
l'apostrophe ajoutée : réimport du fichier exporté identique."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_box_sheet_reader_strips_added_apostrophe():
    from analytics import box_score
    from analytics.csv_safe import safe_csv_text
    raw = box_score.to_csv(box_score.from_csv("equipe,bonnet,nom,buts,tirs\nA,4,=1+2,3,6\nB,5,@Rouge,1,4\n"))
    exported = safe_csv_text(raw)
    assert ",'=1+2," in exported and ",'@Rouge," in exported
    rows = box_score.from_csv(exported)
    assert sorted(r["nom"] for r in rows) == ["=1+2", "@Rouge"]
    assert box_score.to_csv(rows) == raw                     # aller-retour sans apostrophe en double


def test_export_zip_box_sheet_is_neutralised(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1618-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "", "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    sheet = "equipe,bonnet,nom,buts,tirs\nGranville,4,=HYPERLINK(\"x\"),3,6\nRivales,5,Lea,1,4\n"
    client.post(f"/matches/{match_id}/codage/import", files={"files": ("feuille.csv", sheet.encode(), "text/csv")},
                data={"mode": "remplacer"}, headers={"accept": "application/json"})
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    text = z.read(next(n for n in z.namelist() if n.endswith("07_statistiques/feuille_totaux.csv"))).decode("utf-8-sig")
    assert "'=HYPERLINK" in text and ',=HYPERLINK' not in text and '"=HYPERLINK' not in text
