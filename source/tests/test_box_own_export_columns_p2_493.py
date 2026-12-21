"""P2-493 : export « statistiques_joueuses.csv » de l'appli réimporté comme feuille de totaux : arrêts de la gardienne
(« gardienne_arrets ») et buts / tirs par situation (« buts_superiorite », « tirs_penalty », « buts_contre_attaque »…)
étaient listés « colonnes non lues » et perdus. Lus maintenant avec le même sens exact ; les colonnes sans équivalent
dans la feuille de totaux (jeu placé, infériorité, tirs cadrés, passes…) restent dites non lues."""
import os
import uuid

from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

HEAD = ("equipe,joueuse,buts,tirs,tirs_cadres,gardienne_tirs_cadres_subis,gardienne_arrets,gardienne_buts_encaisses,"
        "buts_jeu_place,tirs_jeu_place,buts_superiorite,tirs_superiorite,buts_contre_attaque,tirs_contre_attaque,"
        "buts_penalty,tirs_penalty\n")


def test_own_export_columns_are_read():
    text = HEAD + ("Granville,4,2,3,2,,,,1,1,1,1,0,1,0,0\n"
                   "Granville,1,0,0,0,2,1,1,0,0,0,0,0,0,0,0\n"
                   "Lille,5,1,2,2,,,,0,1,0,0,0,0,1,1\n")
    ignored = []
    rows, errors = parse_files([("statistiques_joueuses.csv", text)], aliases=team_aliases("Granville", "Lille"),
                               ignored=ignored)
    assert not errors, errors
    by = {(r["equipe"], r["joueur"]): r for r in rows}
    assert by[("A", "4")]["buts_sup"] == 1 and by[("A", "4")]["tirs_sup"] == 1 and by[("A", "4")]["tirs_ca"] == 1
    assert by[("A", "1")]["arrets"] == 1  # avant : « gardienne_arrets » non lue
    assert by[("B", "5")]["buts_pen"] == 1 and by[("B", "5")]["tirs_pen"] == 1
    assert "arrets" not in by[("A", "4")]  # case vide = non renseignée, jamais 0
    unread = " ".join(ignored)
    for col in ("gardienne_arrets", "buts_superiorite", "tirs_penalty", "buts_contre_attaque"):
        assert col not in unread
    # P2-494 : tirs cadrés et buts encaissés de la gardienne lus à leur tour (avant : non lus)
    assert by[("A", "4")]["tirs_cadres"] == 2 and by[("A", "1")]["buts_encaisses"] == 1
    for col in ("tirs_cadres", "gardienne_buts_encaisses"):
        assert f"« {col} »" not in unread
    for col in ("buts_jeu_place", "gardienne_tirs_cadres_subis"):
        assert col in unread


def test_situation_goals_above_goals_still_rejected():
    text = HEAD + "Granville,4,1,3,2,,,,0,0,2,2,0,0,0,0\n"
    rows, errors = parse_files([("j.csv", text)], aliases=team_aliases("Granville", "Lille"))
    assert not rows and errors  # 2 buts en supériorité pour 1 but : incohérent, jamais corrigé


def test_app_player_export_reimported_keeps_saves_and_situations():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2493-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    actions = ("periode,chrono,equipe,joueur,type,issue,situation,gardien\n"
               "1,7:00,A,4,tir,but,superiorite,1\n1,6:00,B,5,tir,arret,jeu_place,1\n"
               "2,5:00,A,7,tir,arret,contre_attaque,1\n2,4:00,B,5,tir,but,penalty,1\n")
    data = {"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"}
    r = client.post("/stats/import/new", files=[("files", ("m.csv", actions.encode(), "text/csv"))], data=data,
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    export = client.get(f"/matches/{match_id}/statistiques_joueuses.csv")
    assert export.status_code == 200 and "gardienne_arrets" in export.text
    r = client.post("/stats/import/new", data=data, headers={"accept": "application/json"},
                    files=[("files", ("statistiques_joueuses.csv", export.content, "text/csv"))])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["feuille_joueuses"] >= 4 and not body["erreurs"], body
    unread = " ".join(body["colonnes_non_lues"])
    assert "gardienne_arrets" not in unread and "buts_superiorite" not in unread, unread
    # Liste tronquée à 12 colonnes + « (+N) » : le nombre total de colonnes non lues baisse des 7 colonnes désormais lues
    # (avant : 12 + 16 = 28).
    import re
    more = re.search(r"\(\+(\d+)\)", unread)
    assert 12 + (int(more.group(1)) if more else 0) <= 21, unread
