"""P2-686 : les lignes rejetées d'un import de stats n'étaient montrées qu'une fois (résumé retiré de la session) ;
au rechargement de /statistiques, rien ne disait plus que des lignes du fichier manquaient au rapport. Rappel
persistant du dernier import (repliable), note si le codage a changé depuis, rien sans ligne rejetée, retiré avec
le match et jamais montré à un autre compte."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV_WITH_BAD = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
                "1,6:00,A,5,danse,but\n2,5:00,B,3,tir,arret\n")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2686-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _import(client, csv):
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_rejections_still_listed_after_reload():
    client = _client()
    mid = _import(client, CSV_WITH_BAD)
    first = client.get(f"/matches/{mid}/statistiques?import=1").text
    assert "<b>Import :</b>" in first and 'id="lastImportRejections"' not in first
    again = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="lastImportRejections"' in again
    assert "1 ligne ou fichier rejeté, non compté dans ce rapport." in again
    assert "danse" in again
    assert "modifié depuis" not in again


def test_no_reminder_without_rejection():
    client = _client()
    mid = _import(client, "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n")
    assert 'id="lastImportRejections"' not in client.get(f"/matches/{mid}/statistiques").text


def test_note_when_coding_changed_since_import():
    from db import SessionLocal
    from match_stats_models import MatchStatCoding
    from sqlalchemy import select
    client = _client()
    mid = _import(client, CSV_WITH_BAD)
    with SessionLocal() as db:
        coding = db.scalars(select(MatchStatCoding).where(MatchStatCoding.match_id == mid)).one()
        coding.revision = (coding.revision or 0) + 1
        db.commit()
    page = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="lastImportRejections"' in page and "Le codage a été modifié depuis" in page


def test_other_account_never_sees_it_and_deleted_with_match():
    from match_stats_routes import _import_log_path
    from db import SessionLocal
    from models import Match
    owner = _client()
    mid = _import(owner, CSV_WITH_BAD)
    with SessionLocal() as db:
        path = _import_log_path(db.get(Match, mid))
    assert path.is_file()
    assert _client().get(f"/matches/{mid}/statistiques").status_code in (403, 404)
    r = owner.post(f"/matches/{mid}/supprimer", data={"confirmation": "supprimer"}, follow_redirects=False)
    assert r.status_code in (302, 303), r.text
    assert not path.exists()


def test_p2_688_reminder_printed_and_in_export_zip():
    """P2-688 : le rappel était `noprint` et absent de l'export ZIP → rapport imprimé / exporté sans dire que des
    lignes du fichier manquaient."""
    import io
    import zipfile
    client = _client()
    mid = _import(client, CSV_WITH_BAD)
    page = client.get(f"/matches/{mid}/statistiques").text
    start = page.index('id="lastImportRejections"')
    tag = page[page.rindex("<details", 0, start):page.index(">", start)]
    assert "noprint" not in tag
    r = client.get(f"/matches/{mid}/analysis/export.zip")
    assert r.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        report = next(n for n in z.namelist() if n.endswith("07_statistiques/rapport_statistique.html"))
        readme = next(n for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
        html = z.read(report).decode("utf-8")
        notes = z.read(readme).decode("utf-8")
    assert 'id="lastImportRejections"' in html and "danse" in html
    assert "1 ligne ou fichier rejeté, non compté dans ce rapport" in notes


def test_p2_688_no_reminder_in_zip_without_rejection():
    import io
    import zipfile
    client = _client()
    mid = _import(client, "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n")
    with zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content)) as z:
        readme = next(n for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
        html = next(n for n in z.namelist() if n.endswith("07_statistiques/rapport_statistique.html"))
        assert "rejeté" not in z.read(readme).decode("utf-8")
        assert 'id="lastImportRejections"' not in z.read(html).decode("utf-8")
