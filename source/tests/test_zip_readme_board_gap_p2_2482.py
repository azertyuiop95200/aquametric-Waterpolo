"""P2-2482 : dossier ZIP d'un match codé dont les buts diffèrent du tableau de score relu par l'analyse vidéo (codage 1–1,
tableau relu 4–1) : la page Statistiques et rapport_statistique.html disent l'écart en tête, le README de 07_statistiques
ne disait rien (statistiques_equipes.csv « Buts 1,1 » s'y lisait comme sûr)."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from match_stats_routes import _report_board_gap

CHECK = ('<p class="sub warn" id="scoreBoardCheck" data-status="{}" style="margin:8px 0 0">Contrôle avec le tableau de '
         'score relu par la vidéo : Écart à vérifier : le tableau donne 4–1, le codage 1–1.{}</p>')


def test_gap_note_only_when_not_concordant():
    note = _report_board_gap("<html>" + CHECK.format("ecart", "") + "</html>")
    assert note.startswith("Buts codés comparés au tableau de score relu par l’analyse vidéo (observation à vérifier) : "
                           "Écart à vérifier : le tableau donne 4–1, le codage 1–1.")
    assert note.endswith("(rien n’est corrigé).")
    dup = _report_board_gap(CHECK.format("ecart", ' <span id="scoreBoardCheckDuplicates">Contrôle de cohérence : '
                                                  'doublon probable.</span>'))
    assert "Contrôle de cohérence : doublon probable." in dup
    assert _report_board_gap(CHECK.format("concordant", "")) == ""
    assert _report_board_gap("") == ""


def test_zip_readme_says_board_gap(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    from services import analysis_product
    real = analysis_product.cached_snapshot

    def with_ocr(db, match):
        snap = dict(real(db, match) or {})
        snap["diagnostics"] = dict(snap.get("diagnostics") or {},
                                   latest_repeated_score={"left": 4, "right": 1, "second": 1800.0})
        return snap
    monkeypatch.setattr(analysis_product, "cached_snapshot", with_ocr)
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2482-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:00,B,7,tir,but\n"
    client.post(f"/matches/{mid}/codage/import", files={"files": ("q1.csv", csv_text.encode(), "text/csv")},
                data={"mode": "remplacer"}, follow_redirects=False)
    archive = client.get(f"/matches/{mid}/analysis/export.zip")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        readme = z.read(next(n for n in z.namelist() if n.endswith("/07_statistiques/README.txt"))).decode("utf-8-sig")
        report = z.read(next(n for n in z.namelist() if n.endswith("/07_statistiques/rapport_statistique.html"))).decode()
    assert 'id="scoreBoardCheck"' in report
    assert "Buts codés comparés au tableau de score relu par l’analyse vidéo (observation à vérifier) :" in readme
