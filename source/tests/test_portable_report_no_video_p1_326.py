"""P1-326 : rapport exporté (/analysis/report.html) d'un match créé depuis des fichiers de stats, SANS vidéo. Il
annonçait « Vidéo identifiée mais non analysée … Le lien seul ne permet pas d'observer le match », « Analyse sans
mesures sportives », « La reconnaissance des actions n'est pas activée » et 9 mesures physiques « Non mesuré » — alors
qu'aucune vidéo ni aucun lien n'existe. Même règle que la page résultat (P2-217) : un avis « Match sans vidéo », les
statistiques codées restent."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:55,B,7,tir,arret\n2,5:00,B,7,tir,but\n"


def _client_and_match():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1326-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_export_of_stats_only_match_says_no_video():
    client, match_id = _client_and_match()
    r = client.get(f"/matches/{match_id}/analysis/report.html")
    assert r.status_code == 200
    text = r.text
    assert 'id="noVideoAnalysis"' in text and "Match sans vidéo" in text
    assert "Vidéo identifiée mais non analysée" not in text
    assert "Le lien seul ne permet pas" not in text
    assert "Analyse sans mesures sportives" not in text
    assert "Vitesse de nage" not in text
    assert 'id="codingSummary"' in text  # les statistiques codées restent


def test_export_of_link_only_match_keeps_the_link_notice():
    from db import SessionLocal
    from models import Match
    client, match_id = _client_and_match()
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        m.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        db.commit()
    text = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "Vidéo identifiée mais non analysée" in text
    assert 'id="noVideoAnalysis"' not in text


def test_zip_report_is_the_portable_report_p1_328():
    """P1-328 : le .zip complet contenait un autre rapport (« AquaMetric analysis », « Couverture Ultimate », sans le
    codage) que « Télécharger le rapport (HTML) » ; c'est maintenant le même rapport portable."""
    import io
    import zipfile
    client, match_id = _client_and_match()
    z = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert z.status_code == 200
    with zipfile.ZipFile(io.BytesIO(z.content)) as archive:
        name = next(n for n in archive.namelist() if n.endswith("/01_report/report.html"))
        report = archive.read(name).decode()
        readme = archive.read(next(n for n in archive.namelist() if n.endswith("00_README.txt"))).decode()
    assert "Couverture Ultimate" not in report and "AquaMetric analysis" not in report
    assert 'id="codingSummary"' in report and 'id="noVideoAnalysis"' in report
    assert "officiale" not in readme and "le codage et les fichiers de stats sont dans 07_statistiques" in readme


def test_zip_readme_of_stats_only_match_says_video_files_are_empty():
    """P3-86 : le .zip d'un match sans vidéo contient ~15 fichiers vidéo vides (en-têtes seuls) ; le README le dit
    pour qu'un fichier vide ne soit pas lu comme « aucune action »."""
    import io
    import zipfile
    client, match_id = _client_and_match()
    with zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content)) as archive:
        readme = archive.read(next(n for n in archive.namelist() if n.endswith("00_README.txt"))).decode()
    assert "MATCH SANS VIDÉO" in readme and "non mesuré" in readme and "pas « aucune action »" in readme


def test_zip_readme_of_link_match_has_no_no_video_note():
    import io
    import zipfile
    from db import SessionLocal
    from models import Match
    client, match_id = _client_and_match()
    with SessionLocal() as db:
        m = db.get(Match, match_id)
        m.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        db.commit()
    with zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content)) as archive:
        readme = archive.read(next(n for n in archive.namelist() if n.endswith("00_README.txt"))).decode()
    assert "MATCH SANS VIDÉO" not in readme
