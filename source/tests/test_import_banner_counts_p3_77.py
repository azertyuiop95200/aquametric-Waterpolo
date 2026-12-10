"""P3-77 : bandeau d'import — une feuille de totaux seule affichait « 0 événement retenu … 0 doublon entre fichiers
ignoré » (lu comme un import raté) ; un seul fichier n'a jamais de doublon « entre fichiers »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

BOX = "Equipe;Bonnet;Nom;Buts;Tirs\nLyon;4;Durand;3;5\nNice;9;Blanc;4;9\n"
CSV = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n"


def _banner(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p377-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", f) for f in files],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    part = html[html.index("<b>Import :</b>"):]
    return part[:part.index("</div>")]


def test_box_sheet_only_banner_has_no_zero_event_count():
    banner = _banner([("feuille.csv", BOX.encode(), "text/csv")])
    assert "1 fichier, 0 ligne ou fichier rejeté." in banner and "Feuille de totaux : 2 joueuses enregistrées." in banner
    assert "événement" not in banner and "doublon" not in banner


def test_single_event_file_and_two_files():
    banner = _banner([("m.csv", CSV.encode(), "text/csv")])
    assert "1 fichier, 1 événement retenu, 0 ligne ou fichier rejeté." in banner and "doublon" not in banner
    banner = _banner([("m.csv", CSV.encode(), "text/csv"), ("feuille.csv", BOX.encode(), "text/csv")])
    assert "2 fichiers, 1 événement retenu, 0 ligne ou fichier rejeté, 0 doublon entre fichiers ignoré." in banner


def test_stats_file_labels_list_every_accepted_format():
    """P3-77 : la page résultat annonçait « CSV ou Excel » alors que XML (Sportscode / Nacsport) et JSON sont acceptés."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    result = (root / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert "timeline XML Sportscode / Nacsport ou JSON" in result and "(CSV ou Excel .xlsx" not in result
    assert "CSV, Excel (.xlsx), timeline XML" in (root / "templates" / "match_new.html").read_text(encoding="utf-8")
