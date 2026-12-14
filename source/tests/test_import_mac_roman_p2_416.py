"""P2-416 : CSV enregistré par Excel pour Mac (« Valeurs séparées par des virgules » = Mac Roman).

Avant : lu en Windows-1252 / Latin-1, « arrêt » devenait « arrt », « à côté » « ct » (tirs REJETÉS) et
« 7 Léa Hébert » « 7 La Hbert » (bonnet non séparé du nom)."""
import pytest

from analytics.app_bridge import _decode, merge_csv_files

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "Q1,07:30,A,7 Léa Hébert,tir,but\n"
       "Q1,06:10,B,3 Zoé Müller,tir,arrêt\n"
       "Q1,05:00,A,5 Chloé Garçon,exclusion,\n"
       "Q2,04:00,B,3 Zoé Müller,tir,à côté\n"
       "Q2,03:00,A,7 Léa Hébert,tir,arrêté\n")


def test_mac_roman_csv_keeps_every_action_and_names():
    _, parsed, errors, _ = merge_csv_files([("mac.csv", CSV.encode("mac_roman"))])
    assert not errors, errors
    assert [(e["equipe"], e["joueur"], e["issue"]) for e in parsed if e["type"] == "tir"] == [
        ("A", "7", "but"), ("B", "3", "arret"), ("B", "3", "hors_cadre"), ("A", "7", "arret")]
    assert {e.get("nom") for e in parsed} == {"Léa Hébert", "Zoé Müller", "Chloé Garçon"}


@pytest.mark.parametrize("text", [
    CSV, "ÉQUIPE A,ÉLODIE\n", "ÇA, À CÔTÉ, ARRÊT\n", "Joueuse,l’arrêt – très bien … œuvre\n",
    "naïve, Noël, Saint-Étienne\n", "Ålesund, Øyvind, Søren\n", "Straße, Größe, Müller\n",
    "José, Martín, Peña, Íñigo\n"])
@pytest.mark.parametrize("encoding", ["cp1252", "mac_roman"])
def test_both_8bit_encodings_are_told_apart(text, encoding):
    assert _decode(text.encode(encoding)) == text


def test_utf8_and_plain_ascii_unchanged():
    assert _decode(CSV.encode("utf-8")) == CSV
    assert _decode(b"periode,chrono\n1,7:00\n") == "periode,chrono\n1,7:00\n"


def test_classic_mac_cr_line_endings_are_read():
    # « CSV Macintosh » d'Excel pour Mac : fins de ligne CR seules ; avant, tout le fichier était refusé
    # (« new-line character seen in unquoted field ») et la feuille de totaux levait une exception.
    from analytics import box_score
    _, parsed, errors, _ = merge_csv_files([("mac.csv", CSV.replace("\n", "\r").encode("mac_roman"))])
    assert not errors, errors
    assert len(parsed) == 5
    rows, errs = box_score.parse_files([("f.csv", "Team;Cap;Name;Goals;Shots\rA;4;Martin;3;5\rB;7;Petit;1;2\r")])
    assert not errs and [r["buts"] for r in rows] == [3, 1]


def test_mac_csv_through_import_route():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2416-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", b"periode,chrono,equipe,joueur,type,issue\n"
                                                           b"1,5:00,A,3,tir,but\n", "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    box = "Equipe;Bonnet;Nom;Buts;Tirs\rLyon;4;Hébert;3;5\rNice;9;Müller;1;9\r".encode("mac_roman")
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("mac.csv", CSV.replace("\n", "\r").encode("mac_roman"), "text/csv")),
                           ("files", ("feuille.csv", box, "text/csv"))],
                    data={"mode": "remplacer"})
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 5 and r.json()["feuille_joueuses"] == 2
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert "Hébert" in page and "Hbert" not in page
