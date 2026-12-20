"""P2-734 : « Ajouter au codage » (ou une feuille de totaux seule) écrasait le résumé du dernier import : les lignes
rejetées de l'import PRÉCÉDENT, jamais comptées, disparaissaient du rappel du rapport (et l'avertissement « réussite
au tir surestimée » de P1-716 avec elles). Elles sont reprises tant que le codage n'a pas changé entre les deux imports ;
« Remplacer » repart de zéro (le fichier précédent n'est plus dans le codage)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

FIRST = ("periode,chrono,equipe,joueur,type,issue\n"
         "1,7:00,A,5,tir,but\n1,6:00,A,6,tir,rate\n1,5:00,B,4,tir,arret\n")
SECOND = "periode,chrono,equipe,joueur,type,issue\n2,7:00,A,8,tir,but\n2,6:00,B,9,tir,but\n"


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2734-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new_match(client):
    r = client.post("/stats/import/new", files=[("files", ("p1.csv", FIRST.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _add(client, match_id, mode):
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": mode},
                    files=[("files", ("p2.csv", SECOND.encode(), "text/csv"))], follow_redirects=False)
    assert r.status_code == 303, r.text


def test_append_keeps_previous_rejected_shot_in_reminder_and_warning():
    client = _client()
    match_id = _new_match(client)
    _add(client, match_id, "ajouter")
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "import précédent" in html and "rate" in html
    part = html[html.index('id="rejectedShots"'):][:600]
    assert "Dont 1 tir (Lyon 1)" in part and "SURESTIMÉE" in part, part
    assert "Réussite au tir de Lyon surestimée : 1 tir non marqué rejeté" in html
    from match_stats_routes import _last_import_text
    from db import SessionLocal
    from models import Match
    db = SessionLocal()
    try:
        text = _last_import_text(db.get(Match, match_id))
    finally:
        db.close()
    assert "1 ligne ou fichier rejeté" in text and "Dont 1 tir" in text


def test_second_append_does_not_double_count():
    client = _client()
    match_id = _new_match(client)
    _add(client, match_id, "ajouter")
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("p3.csv", b"periode,chrono,equipe,joueur,type,issue\n3,7:00,A,2,tir,but\n",
                                      "text/csv"))], follow_redirects=False)
    assert r.status_code == 303
    html = client.get(f"/matches/{match_id}/statistiques").text
    part = html[html.index('id="rejectedShots"'):][:600]
    assert "Dont 1 tir (Lyon 1)" in part, part
    assert html.count("import précédent (") >= 1 and "import précédent (" + "import précédent" not in html


def test_replace_starts_over():
    client = _client()
    match_id = _new_match(client)
    _add(client, match_id, "remplacer")
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="rejectedShots"' not in html and "import précédent" not in html


def test_not_carried_after_coding_changed():
    client = _client()
    match_id = _new_match(client)
    from db import SessionLocal
    from match_stats_routes import _coding
    db = SessionLocal()
    try:
        coding = _coding(db, match_id)
        coding.revision += 1  # codage modifié (le tir rejeté a pu être recodé à la main)
        db.commit()
    finally:
        db.close()
    _add(client, match_id, "ajouter")
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert 'id="rejectedShots"' not in html and "import précédent" not in html


# P2-735 : bandeau d'un import « Ajouter » : nombre ajouté et total du codage dits séparément (avant : « 4 événements
# retenus » pour un fichier de 2 lignes), lignes rejetées reprises de l'import précédent signalées comme telles.

def test_append_banner_counts_added_events_and_carried_rejections():
    client = _client()
    match_id = _new_match(client)
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("p2.csv", SECOND.encode(), "text/csv"))])
    assert r.status_code == 200
    assert "2 événements ajoutés au codage (4 au total)" in r.text, r.text[:3000]
    assert "1 ligne ou fichier rejeté (dont 1 à l'import précédent, toujours non comptée)" in r.text


def test_import_counts_unchanged_for_first_import():
    from match_stats_routes import _import_counts
    assert _import_counts({"files": 1, "kept": 3, "error_count": 1}) == \
        "1 fichier, 3 événements retenus, 1 ligne ou fichier rejeté."
