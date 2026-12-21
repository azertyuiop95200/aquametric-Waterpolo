"""P3-614 : actions_fusionnees.csv (« ; » + BOM = Excel français) écrit les décimaux avec une virgule."""
from types import SimpleNamespace


def test_fusion_csv_uses_decimal_comma(monkeypatch):
    import tracking3d_routes as tr
    event = {"t_fichier": 12.5, "t_youtube": 112.5, "type": "tir", "equipe": "=Lille", "acteur": "7",
             "vitesse_kmh": 41.2, "hauteur_max_m": 1.85, "confiance": 0.8, "compte": 1, "source": "both",
             "note": "=HYPERLINK(\"x\")"}
    monkeypatch.setattr(tr, "_user", lambda request, db: object())
    monkeypatch.setattr(tr, "_job", lambda db, user, job_id: SimpleNamespace(id=job_id))
    monkeypatch.setattr(tr, "_gemini_run", lambda db, job: None)
    monkeypatch.setattr(tr, "_fusion_for", lambda job, run: {"events": [event]})
    text = tr.tracking_fusion_csv(1, request=None, db=None).body.decode("utf-8")
    line = text.splitlines()[1]
    cells = line.split(";")
    assert cells[0] == "12,5" and cells[1] == "112,5"
    assert "41,2" in cells and "1,85" in cells and "0,8" in cells
    assert "'=Lille" in cells                       # formules toujours neutralisées (P1-163)
    assert "les deux" in cells and "1" in cells     # entiers et libellés inchangés
    assert "41.2" not in line and "12.5" not in line


def test_export_zip_detected_actions_csv_is_safe_and_french():
    """P1-615 / P3-614 : 09_tactique/actions_detectees.csv de l'export ZIP (« ; » + BOM) : formules du texte IA
    neutralisées, décimaux avec une virgule."""
    from services.tactics_link import actions_csv
    text = actions_csv([{"t_fichier": 12.5, "t_youtube": 75.5, "type": "tir", "equipe": "=Bleus", "acteur": "+A4",
                         "bonnet_gemini": 7, "source": "gemini", "confiance": 0.8, "vitesse_kmh": 41.2,
                         "preuve": "=SOMME(A1:A9)"}])
    cells = text.splitlines()[1].split(";")
    assert cells[:2] == ["12,5", "75,5"] and "0,8" in cells and "41,2" in cells and "7" in cells
    assert "'=Bleus" in cells and "'+A4" in cells and "'=SOMME(A1:A9)" in cells


def test_export_zip_csv_helpers_neutralise_formulas():
    """P1-615 : CSV de l'export ZIP (séquences, contexte de recherche / effectifs, schémas de buts) — un nom ou une
    note commençant par « = », « + », « @ » n'est jamais exécuté comme formule ; les nombres négatifs restent intacts."""
    from services import analysis_research_context, deep_analysis_sequences, team_scoring_patterns
    rows = [{"name": "=HYPERLINK(1)", "note": "@cmd", "cap": -3, "delta": "-2"}]
    for fn in (deep_analysis_sequences._csv_text, analysis_research_context._csv, team_scoring_patterns._csv_text):
        line = fn(["name", "note", "cap", "delta"], rows).splitlines()[1]
        assert line == "'=HYPERLINK(1),'@cmd,-3,-2", (fn.__module__, line)


def test_raw_csv_downloads_neutralise_team_names(monkeypatch, tmp_path):
    """P1-616 : joueuses.csv / evenements.csv bruts (Tracking 3D, match local) téléchargés : nom d'équipe saisi
    « =HYPERLINK(…) » neutralisé à l'envoi ; le fichier sur disque (relu par le calcul) reste inchangé."""
    import tracking3d_routes as tr
    from analytics.csv_safe import safe_csv_text
    raw = "\ufeffequipe;numero;distance_m\r\n=HYPERLINK(1);7;-12.5\r\nBleus;3;310.0\r\n"
    assert safe_csv_text(raw, ";") == "\ufeffequipe;numero;distance_m\r\n'=HYPERLINK(1);7;-12.5\r\nBleus;3;310.0\r\n"
    res = tmp_path / "resultats"
    res.mkdir()
    (res / "joueuses.csv").write_text(raw, encoding="utf-8")
    monkeypatch.setattr(tr, "_user", lambda request, db: object())
    monkeypatch.setattr(tr, "_job", lambda db, user, job_id: SimpleNamespace(id=job_id))
    monkeypatch.setattr(tr, "_dir", lambda job: tmp_path)
    body = tr.tracking_file(1, "joueuses.csv", request=None, db=None).body.decode("utf-8")
    assert "\n'=HYPERLINK" in body and "-12.5" in body
    assert (res / "joueuses.csv").read_bytes() == raw.encode("utf-8")


def test_local_match_raw_csv_download_is_neutralised(monkeypatch, tmp_path):
    """P1-616 : même neutralisation pour `/analyser/match/{id}/fichier/evenements.csv` (logiciel local)."""
    import local_start_routes as ls
    (tmp_path / "evenements.csv").write_text("t;equipe\n1.5;@Rouges\n", encoding="utf-8")
    monkeypatch.setattr(ls, "local_user", lambda request, db: object())
    monkeypatch.setattr(ls, "_match_or_404", lambda db, user, match_id: SimpleNamespace(id=match_id))
    monkeypatch.setattr(ls, "chain_dir", lambda m: tmp_path)
    resp = ls.match_file(4, "evenements.csv", request=None, db=None)
    assert resp.body.decode("utf-8") == "t;equipe\n1.5;'@Rouges\n"  # fins de ligne d'origine gardées
    assert 'filename="match_4_evenements.csv"' in resp.headers["content-disposition"]


def test_coding_csv_export_is_neutralised_and_round_trips():
    """P1-617 : `/statistiques.csv` et `07_statistiques/evenements_codes.csv` (codage brut, fait pour être réimporté) :
    nom importé « =1+2 » écrit « '=1+2 » (jamais exécuté), et la relecture retire l'apostrophe (aller-retour identique)."""
    from analytics.app_bridge import rows_to_csv
    from analytics.csv_safe import safe_csv_text, unsafe_cell
    from analytics.events import load_events
    raw = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:30,A,3,tir,but,=1+2\n1,6:10,B,9,tir,arret,@Rouge\n"
           "1,5:00,A,4,tir,but,'apostrophe\n")
    exported = safe_csv_text(raw)
    assert "\n1,7:30,A,3,tir,but,'=1+2\n" in exported and ",'@Rouge\n" in exported and ",'apostrophe\n" in exported
    assert "\r\n" not in exported
    rows, errors = load_events(exported)
    assert not errors and [r["nom"] for r in rows] == ["=1+2", "@Rouge", "'apostrophe"]
    assert unsafe_cell("'-3") == "-3" and unsafe_cell("'") == "'" and unsafe_cell(7) == 7
    assert rows_to_csv  # import du module (réimport : app_bridge retire aussi l'apostrophe, test web ci-dessous)


def test_coding_csv_reimport_keeps_original_names():
    import os
    import uuid
    import pytest
    pytest.importorskip("fastapi")
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1617-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    csv_in = "periode,chrono,equipe,joueur,type,issue,nom\n1,7:30,A,3,tir,but,=1+2\n1,6:10,B,9,tir,arret,Lea\n"
    assert client.post(f"/matches/{mid}/codage/import", files={"files": ("q.csv", csv_in.encode(), "text/csv")},
                       data={"mode": "remplacer"}, follow_redirects=False).status_code == 303
    out = client.get(f"/matches/{mid}/statistiques.csv").text
    assert "'=1+2" in out and ",=1+2" not in out
    assert client.post(f"/matches/{mid}/codage/import", files={"files": ("re.csv", out.encode(), "text/csv")},
                       data={"mode": "remplacer"}, follow_redirects=False).status_code == 303
    again = client.get(f"/matches/{mid}/statistiques.csv").text
    assert again == out                                      # aller-retour identique, pas d'apostrophe en double


def test_tracking3d_raw_csv_excel_variant_uses_decimal_comma(monkeypatch, tmp_path):
    """P3-619 : joueuses.csv / evenements.csv Tracking 3D (« ; » + point décimal) illisibles dans Excel français
    (« 6.4 » lu comme une date) : variante `?excel=1` en virgule décimale, formules neutralisées ; le brut ne change pas."""
    import tracking3d_routes as tr
    raw = "\ufeffequipe;numero;distance_m;t\r\n=HYPERLINK(1);7;-12.5;1e3\r\nBleus 2.0;3;310.0;4\r\n"
    res = tmp_path / "resultats"
    res.mkdir()
    (res / "joueuses.csv").write_text(raw, encoding="utf-8")
    monkeypatch.setattr(tr, "_user", lambda request, db: object())
    monkeypatch.setattr(tr, "_job", lambda db, user, job_id: SimpleNamespace(id=job_id))
    monkeypatch.setattr(tr, "_dir", lambda job: tmp_path)
    resp = tr.tracking_file(5, "joueuses.csv", request=None, db=None, excel=1)
    assert resp.body.decode("utf-8").replace("\r\n", "\n") == ("\ufeffequipe;numero;distance_m;t\n'=HYPERLINK(1);7;-12,5;1e3\n"
                                         "Bleus 2.0;3;310,0;4\n")
    assert 'filename="joueuses_excel_job_5.csv"' in resp.headers["content-disposition"]
    assert "-12.5" in tr.tracking_file(5, "joueuses.csv", request=None, db=None).body.decode("utf-8")
    assert (res / "joueuses.csv").read_bytes() == raw.encode("utf-8")


def test_trajectory_and_ball_csv_downloads_are_neutralised(monkeypatch, tmp_path):
    """P1-620 : trajectoires.csv / ballon.csv (« , ») servis bruts alors que « equipe » / « joueuse » / « porteuse »
    sont des noms saisis : « =HYPERLINK(…) » neutralisé à l'envoi (Tracking 3D et match local) ; nombres et disque intacts."""
    import local_start_routes as ls
    import tracking3d_routes as tr
    raw = "frame,t_s,id,joueuse,equipe,x_m,y_m,z_m\n0,0.0,1,7,=HYPERLINK(1),-1.25,3.5,0.2\n"
    res = tmp_path / "resultats"
    res.mkdir()
    for name in ("trajectoires.csv", "ballon.csv"):
        (res / name).write_text(raw, encoding="utf-8")
    monkeypatch.setattr(tr, "_user", lambda request, db: object())
    monkeypatch.setattr(tr, "_job", lambda db, user, job_id: SimpleNamespace(id=job_id))
    monkeypatch.setattr(tr, "_dir", lambda job: tmp_path)
    for name in ("trajectoires.csv", "ballon.csv"):
        body = tr.tracking_file(2, name, request=None, db=None).body.decode("utf-8")
        assert ",'=HYPERLINK(1),-1.25," in body, name
    monkeypatch.setattr(ls, "local_user", lambda request, db: object())
    monkeypatch.setattr(ls, "_match_or_404", lambda db, user, match_id: SimpleNamespace(id=match_id))
    monkeypatch.setattr(ls, "chain_dir", lambda m: res)
    resp = ls.match_file(3, "trajectoires.csv", request=None, db=None)
    assert ",'=HYPERLINK(1),-1.25," in resp.body.decode("utf-8")
    assert 'filename="match_3_trajectoires.csv"' in resp.headers["content-disposition"]
    assert (res / "trajectoires.csv").read_text(encoding="utf-8") == raw
