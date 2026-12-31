"""P2-2391 (sonde du passage 679) : match sans codage, tableau d'équipes de mi-temps (3 – 1) puis feuilles par joueuse
« Q1.csv » + « Q2.csv » ajoutées (feuille partielle, totaux de « Q1.csv » : 1 – 0). La page du match écrivait
« Feuille de totaux importée (3 joueuses) · buts Granville 3 – 1 Lille » puis « buts = somme des lignes de joueuses »
(faux : 3 – 1 vient du tableau d'équipes). Feuille partielle seule : ses buts (une partie du match) étaient donnés comme
le score du match, jusque dans la liste des matchs et le JSON."""
import html as H
import re
import uuid

Q1 = "Equipe;Bonnet;Buts;Tirs\nGranville;4;1;1\nGranville;7;0;1\nLille;9;0;1\n"
Q2 = "Equipe;Bonnet;Buts;Tirs\nGranville;4;0;1\nGranville;7;1;2\nLille;9;1;1\n"
MT = "Statistique;Granville MT1;Granville MT2;Lille MT1;Lille MT2\nButs;3;0;1;0\n"


def _text(page):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", H.unescape(page)))


def _add_sheets(client, mid):
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("Q1.csv", Q1.encode(), "text/csv")), ("files", ("Q2.csv", Q2.encode(), "text/csv"))])
    assert r.status_code == 200, r.text


def test_buts_du_tableau_d_equipes_dits():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("equipes_mt.csv", MT.encode(), "text/csv"))],
                    data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    _add_sheets(client, mid)
    page = _text(client.get(f"/matches/{mid}").text)
    assert "Feuille de totaux importée (3 joueuses)" in page
    assert "(buts du tableau d'équipes importé)" in page.replace("’", "'")
    assert "buts = somme des lignes de joueuses" not in page
    assert "buts complétés par le tableau d’équipes importé" in page


def test_feuille_partielle_seule_pas_score_du_match():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    opp = f"Lille {uuid.uuid4().hex[:5]}"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": opp,
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    _add_sheets(client, mid)
    page = _text(client.get(f"/matches/{mid}").text)
    assert "buts de cette partie seulement, pas le score du match" in page, page[:3000]
    assert "buts = somme des lignes de joueuses" in page
    listing = client.get("/matches").text
    row = listing[listing.find(f"/matches/{mid}/analysis/result"):]
    row = row[:row.find("</tr>")]
    assert "data-score-source" not in row and "1 – 0" not in row, row
    from db import SessionLocal
    from models import Match
    from services.coded_stats_notice import coded_stats_json
    with SessionLocal() as db:
        js = coded_stats_json(db, db.get(Match, mid))
    assert js["score"] == {"A": None, "B": None}
    assert js["sheet_goals"] == {"A": 1, "B": 0} and "Q1.csv" in js["partial_scope"]
