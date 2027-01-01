"""P2-2473 : dossier ZIP d'un codage partiel (P3, P4 sans aucune action) : statistiques_equipes.csv « Buts 2,1 » se
lisait comme le score du match — le README de 07_statistiques ne disait ni que le codage est partiel, ni le score final
des fichiers de totaux importés (3 – 1), alors que la page et le rapport le disent."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ACTIONS = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n2,06:30,A,7,tir,but\n"
           "2,05:00,B,5,tir,but\n")


def _readme(files):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2473-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    return z.read([n for n in z.namelist() if n.endswith("07_statistiques/README.txt")][0]).decode()


def test_partial_coding_said_in_export_readme():
    text = _readme([("actions.csv", ACTIONS),
                    ("equipes.csv", "Statistique;Rouen;Nice\n1re mi-temps;3;1\n2e mi-temps;0;0\nButs;3;1\n")])
    assert ("Codage partiel : périodes 3, 4 sans aucune action codée — statistiques_equipes.csv / "
            "statistiques_joueuses.csv / statistiques_periodes.csv ne comptent que les périodes codées (buts codés "
            "Rouen 2 – 1 Nice), pas le match entier") in text
    assert "score final d'après les fichiers de totaux importés : 3 – 1 (tableau d'équipes importé" in text


def test_partial_coding_without_sheet_and_full_coding():
    text = _readme([("actions.csv", ACTIONS)])
    assert "Codage partiel : périodes 3, 4" in text and "score final d'après" not in text
    full = ACTIONS + "3,05:00,A,4,tir,arret\n4,05:00,B,5,tir,arret\n"
    assert "Codage partiel" not in _readme([("actions.csv", full)])


def test_silent_team_said_in_export_readme_p2_2474():
    """P2-2474 : codage court d'une seule équipe : « Buts 4,0 » / « Tirs 12,0 » du tableur sans réserve dans le dossier."""
    one = "periode,chrono,equipe,joueur,type,issue\n" + "".join(
        f"{p},0{7 - i}:00,A,4,tir,{'but' if i % 2 else 'arret'}\n" for p in (1, 2, 3, 4) for i in range(3))
    text = _readme([("actions.csv", one)])
    assert ("Nice : aucune action codée dans ce codage (extrait d'une seule équipe ?) — ses 0 (buts, tirs…) dans "
            "statistiques_equipes.csv / statistiques_periodes.csv ne sont pas des valeurs mesurées") in text
    assert "aucune action codée dans ce codage" not in _readme([("actions.csv", ACTIONS)])


def test_silent_team_goal_rejected_said_p2_2591():
    """P2-2591 : la seule action de Nice (un but au chrono impossible) rejetée à l'import : la raison sûre est dite."""
    one = "periode,chrono,equipe,joueur,type,issue\n" + "".join(
        f"{p},0{7 - i}:00,A,4,tir,{'but' if i % 2 else 'arret'}\n" for p in (1, 2, 3, 4) for i in range(3))
    text = _readme([("actions.csv", one + "2,09:30,B,5,tir,but\n")])
    assert ("Nice : aucune action comptée dans ce codage (1 but rejeté de Nice au dernier import, à recoder) — ses 0 "
            "(buts, tirs…)") in text, text
    assert "extrait d'une seule équipe" not in text
