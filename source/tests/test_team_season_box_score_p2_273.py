"""P2-273 : le cumul d'équipe (fiche équipe) ignorait les matchs dont la seule donnée est une feuille de totaux par
joueuse importée. Ils comptent maintenant pour les colonnes données à TOUTES les joueuses de l'équipe (somme telle
qu'importée) ; une colonne manquante sur une ligne = non mesurée pour ce match, jamais 0."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

# match codé sur 4 périodes : A 2 buts / 3 tirs
CODED = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,6:00,A,4,tir,arret\n2,5:00,A,5,tir,but\n"
         "3,4:00,B,7,tir,but\n4,3:00,B,7,tir,hors_cadre\n")
# feuille seule : A 3 buts / 7 tirs ; exclusions données pour une seule joueuse de A -> non mesurées
BOX = ("equipe,bonnet,nom,buts,tirs,exclusions\nA,3,Alice,2,4,1\nA,5,Léa,1,3,\nB,4,Rivale,1,2,0\n")


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def _import(client, team, opp, name, content):
    r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": opp}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/")[2])


def test_team_cumul_includes_box_score_only_match():
    from fastapi.testclient import TestClient
    from main import app
    from db import SessionLocal
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2273-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    ids = [_import(client, team, "Nice", "m.csv", CODED), _import(client, team, "Sète", "feuille.csv", BOX)]
    with SessionLocal() as db:
        assert len({db.get(Match, i).team_id for i in ids}) == 1
        team_id = db.get(Match, ids[0]).team_id
    html = client.get(f"/teams/{team_id}").text
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "Cumul sur 2 matchs" in t
    assert "Dont 1 match à feuille de totaux seule" in t

    def row(key):
        m = re.search(r'<tr data-season-key="%s">(.*?)</tr>' % key, sec)
        return _text(m.group(1)).strip() if m else None
    assert row("buts") == "Buts 5 2,5 2 / 2"
    assert row("tirs") == "Tirs 10 5,0 2 / 2"
    assert row("pct_tir") == "Réussite au tir % 50 % – 2 / 2"  # 5 / 10
    assert row("cadres") == "Tirs cadrés 3 3,0 1 / 2"  # 2 buts + 1 arrêt codés ; la feuille ne donne pas les cadrés
    assert row("exclusions_commises") is None  # colonne incomplète sur la feuille, jamais codée


def test_box_values_require_column_for_every_player():
    from services.team_season_stats import _box_values
    rows = [{"equipe": "A", "buts": 2, "tirs": 4, "exclusions": 1}, {"equipe": "A", "buts": 0, "tirs": 0},
            {"equipe": "B", "buts": 5}]
    v = _box_values(rows, "A")
    assert v["buts"] == (2, None) and v["tirs"] == (4, None) and v["pct_tir"] == (50, None)
    assert "exclusions_commises" not in v
    assert _box_values(rows, "C") == {}
