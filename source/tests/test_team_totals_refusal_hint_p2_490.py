"""P2-490 : tableau de totaux PAR ÉQUIPE (une ligne par indicateur : export « Tableur équipes » de l'appli, récapitulatif
officiel) ou totaux par période et par équipe importés comme fichier de stats : refus expliqué (ce n'est pas un fichier
action par action ; formats acceptés rappelés). Avant : seulement « colonnes obligatoires absentes : periode, chrono,
equipe, type ». Rien n'est importé ni inventé (aucune action datée déduite de totaux)."""
import os
import uuid

from analytics.app_bridge import merge_csv_files

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _errors(name, text):
    merged, _, errors, _ = merge_csv_files([(name, text)])
    return errors


def test_team_totals_sheet_explained():
    for first in ("indicateur", "Statistique", "Indicator", "Statistics"):
        err = _errors("eq.csv", f"{first},Granville,Lille\nButs,1,2\nTirs,4,2\n")
        assert len(err) == 1 and "tableau de totaux par équipe" in err[0]
        assert "feuille de totaux par joueuse" in err[0] and "colonnes obligatoires absentes" in err[0]


def test_period_totals_sheet_explained():
    err = _errors("per.csv", "equipe,periode,buts,encaisses,tirs\nGranville,1,1,0,2\nLille,1,0,1,0\n")
    assert len(err) == 1 and "totaux par période et par équipe" in err[0]


def test_other_refusals_unchanged():
    assert _errors("x.csv", "foo,bar\n1,2\n") == ["x.csv : colonnes obligatoires absentes : periode, chrono, equipe, type"]
    err = _errors("t.csv", "periode,equipe,type,temps\n1,A,tir,7:00\n")
    assert err and "totaux" not in err[0]


def test_app_own_team_export_reimported_is_refused_with_explanation():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2490-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,B,5,tir,arret\n"
    data = {"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"}
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv_text.encode(), "text/csv"))], data=data,
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    for path, words in (("statistiques_equipes.csv", "tableau de totaux par équipe"),
                        ("statistiques_periodes.csv", "totaux par période et par équipe")):
        export = client.get(f"/matches/{match_id}/{path}")
        assert export.status_code == 200
        r = client.post("/stats/import/new", files=[("files", (path, export.content, "text/csv"))], data=data,
                        follow_redirects=False)
        assert r.status_code == 400 and words in r.json()["detail"], r.text
