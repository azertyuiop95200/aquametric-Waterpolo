"""P2-627 : à 360 px la liste « Vos matchs » (tableau de 9 colonnes, largeur minimale 620 px) ne montrait que date,
équipe et adversaire : score, statistiques, statut et boutons Modifier / Supprimer étaient hors écran sans indice de
défilement. Sur mobile chaque match devient une carte étiquetée."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_matches_list_cells_are_labelled_for_mobile_cards():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2627-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    events = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    client.post("/stats/import/new", files=[("files", ("codage.csv", events.encode(), "text/csv"))],
                data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    page = client.get("/matches")
    assert page.status_code == 200
    html = page.text
    labels = ("Date", "Équipe", "Adversaire", "Score codé", "Compétition", "Vidéo", "Statistiques", "Statut")
    for i, label in enumerate(labels, 1):
        assert f'#matchesTable td:nth-child({i})::before{{content:"{label} : "}}' in html
    row = html[html.index("<td>Granville</td>"):]
    assert row.split("</tr>")[0].count("<td>") == 8   # Actions = 9e cellule, sans étiquette
    assert "@media(max-width:700px){ #matchesTable table" in html
    assert "width:auto;min-width:0}" in html and "tr:has(th){display:none}" in html
