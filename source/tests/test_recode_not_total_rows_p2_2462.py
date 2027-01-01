"""P2-2462 : une ligne « Total » en bas d'un export (rejetée « ligne de totaux : non lue ») était proposée comme action à
recoder : lien « Coder à la main : PTotal » sur la page d'import. Une ligne de totaux (ou un bloc sous un en-tête répété)
n'est pas une action : elle reste dite, jamais proposée au codage à la main ; les vraies actions rejetées le restent."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("Match Lyon - Nice;;;;;\n;;;;;\nPériode;Chrono;Équipe;N°;Action;Résultat\n1;7:40;Lyon;4;Tir;But\n"
       "1;7:02;Nice;9;Tir;Raté\n3;7:10;Lyon;4;Tir;But\n;;;;;\nTotal;;;;;\n")


def test_total_row_not_offered_for_hand_coding():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p22462-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    assert "ligne de totaux : non lue" in html  # toujours dite
    assert "Coder à la main : PTotal" not in html and "Total" not in html.split("Coder ces actions à la main")[-1][:2000]
    assert "Coder à la main : P1 7:02 Nice #9 tir" in html  # vraie action rejetée (issue ambiguë) : toujours proposée
