"""P2-517 : la fiche joueuse affiche les fautes personnelles PAR PÉRIODE de chaque match (feuille de totaux importée
P2-515/516, ou tableur joueuses du codage P2-40) : « Fautes perso. par période : P1 1 · P3 1 ». Période sans valeur =
non affichée (jamais 0 supposé), aucun total sur les matchs."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CODED = ("periode,chrono,equipe,joueur,type,issue,nom\n1,7:00,A,3,tir,but,Alice Martin\n2,6:00,A,3,exclusion,,\n"
         "2,5:00,B,4,tir,but,\n3,4:00,B,4,tir,hors_cadre,\n4,3:00,B,4,tir,hors_cadre,\n")
BOX = ("equipe,bonnet,nom,buts,fautes_personnelles,fautes_perso_p1,fautes_perso_p3\n"
       "A,3,Alice Martin,2,2,1,1\nA,5,Léa,0,1,,\nB,4,Rivale,1,0,0,0\n")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def test_foul_periods_helper_never_assumes_zero():
    from services.player_coded_stats import _foul_periods
    assert _foul_periods({"fautes_perso_p1": "1", "fautes_perso_p2": "", "fautes_perso_p5": 0}) == [
        ("P1", 1), ("prol. 1", 0)]
    assert _foul_periods({"buts": 2}) == []


def test_player_page_shows_foul_periods_per_match():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2517-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Lyon {uuid.uuid4().hex[:6]}"
    ids = []
    for opp, name, content in (("Nice", "m.csv", CODED), ("Sète", "feuille.csv", BOX)):
        r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                        data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
        assert r.status_code == 303, r.text
        ids.append(int(r.headers["location"].split("/")[2]))
    with SessionLocal() as db:
        team_id = {db.get(Match, i).team_id for i in ids}.pop()
    client.post(f"/teams/{team_id}/players", data={"name": "Alice Martin", "cap_number": "3"}, follow_redirects=False)
    client.post(f"/teams/{team_id}/players", data={"name": "Léa", "cap_number": "5"}, follow_redirects=False)
    page = client.get(f"/teams/{team_id}").text
    pids = dict((n, int(i)) for i, n in re.findall(r'href="/players/(\d+)"[^>]*>(?:[^<]*?)(Alice Martin|Léa)', page))
    sec = client.get(f"/players/{pids['Alice Martin']}").text
    sec = sec[sec.index('id="codedHistory"'):]
    sec = sec[:sec.index("</section>")]
    rows = re.findall(r"<tr>(.*?)</tr>", sec[sec.index("<tbody>"):sec.index("</tbody>")])
    box_row = _text(next(r for r in rows if f"/matches/{ids[1]}/" in r))
    assert "Fautes perso. par période : P1 1 · P3 1" in box_row, box_row
    coded_row = _text(next(r for r in rows if f"/matches/{ids[0]}/" in r))
    # P2-518 : colonnes du codage pour TOUTES les périodes codées (faute nominative codée dans le match -> 0 mesuré)
    assert "Fautes perso. par période : P1 0 · P2 1 · P3 0 · P4 0 " in coded_row, coded_row
    lea = client.get(f"/players/{pids['Léa']}").text
    assert "data-foul-periods" not in lea  # cases vides : rien d'affiché, jamais 0 supposé
