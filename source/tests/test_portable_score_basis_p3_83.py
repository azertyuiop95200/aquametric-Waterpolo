"""P3-83 : la phrase générique du rapport portable « Aucun score final… sans couverture complète » contredisait le score
de la feuille de totaux (ou d'un codage des 4 périodes) affiché plus haut ; elle nomme maintenant la source du score,
et reste inchangée quand le codage est partiel."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

FA = "bonnet,nom,buts,tirs\n3,Alice,2,4\n5,Léa,1,3\n"
FB = "bonnet,nom,buts,tirs\n4,Rivale,1,5\n7,Autre,0,1\n"
GENERIC = "Aucun score final ou taux d’efficacité global ne peut être déduit sans couverture complète."


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p383-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _basis(html):
    i = html.index('id="scoreBasis"')
    return html[i:html.index("</p>", i)]


def _new(client, files):
    r = client.post("/stats/import/new", files=files,
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    return int(r.headers["location"].split("/")[2])


def test_box_score_names_its_score():
    client = _client()
    mid = _new(client, [("files", ("Rouen.csv", FA.encode(), "text/csv")),
                        ("files", ("Nice.csv", FB.encode(), "text/csv"))])
    basis = _basis(client.get(f"/matches/{mid}/analysis/report.html").text)
    assert "Score final 3 – 1" in basis and "feuille de totaux" in basis
    assert GENERIC not in basis


def _journal(periods):
    lines = ["periode,chrono,equipe,joueur,type,issue"]
    for p in periods:
        lines.append(f"{p},07:00,A,3,tir,but")
        lines.append(f"{p},05:00,B,4,tir,arret")
    return "\n".join(lines) + "\n"


def test_complete_coding_names_its_score_partial_keeps_generic():
    client = _client()
    mid = _new(client, [("files", ("journal.csv", _journal([1, 2, 3, 4]).encode(), "text/csv"))])
    basis = _basis(client.get(f"/matches/{mid}/analysis/report.html").text)
    assert "Score 4 – 0" in basis and "codage" in basis and GENERIC not in basis

    mid2 = _new(client, [("files", ("journal.csv", _journal([1, 2]).encode(), "text/csv"))])
    basis2 = _basis(client.get(f"/matches/{mid2}/analysis/report.html").text)
    assert GENERIC in basis2 and "Score 2" not in basis2
