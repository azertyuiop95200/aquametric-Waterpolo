"""P2-2430 / P2-2431 (lacune 682) : un match à feuille par joueuse incohérente (gardiennes de Granville : 5 arrêts + 3 buts encaissés,
Lille 1 but sur 6 tirs) était compté sans réserve dans le cumul de l'équipe (buts, arrêts) et dans le bilan V / N / D (score 2 – 1),
alors que partout ailleurs ce score est « à vérifier » (P1-2421) et ces arrêts « non fiables » (P1-2411). Ses buts et arrêts sont
hors cumul (ses autres colonnes comptées) et le match est hors bilan ; c'est dit."""
import re
import uuid

from tests.test_report_saves_checks_p1_2411 import BAD, GOOD


def _text(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))


def _import(client, team, text):
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", text.encode(), "text/csv"))],
                    data={"team_name": team, "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _team_page(sheets):
    from tests.test_agent_import_pipeline import _client
    from db import SessionLocal
    from models import Match
    client = _client()
    team = f"Granville {uuid.uuid4().hex[:6]}"
    ids = [_import(client, team, s.replace("Granville", team)) for s in sheets]
    with SessionLocal() as db:
        team_id = db.get(Match, ids[0]).team_id
    return client.get(f"/teams/{team_id}").text


def _row(sec, key):
    m = re.search(rf'<tr data-season-key="{key}">(.*?)</tr>', sec)
    return _text(m.group(1)).strip() if m else None


def test_feuille_incoherente_buts_et_arrets_hors_cumul_et_hors_bilan():
    html = _team_page([GOOD, BAD])
    sec = html[html.index('id="teamSeason"'):]
    sec = sec[:sec.index("</section>")]
    t = _text(sec)
    assert "Cumul sur 2 matchs" in t, t
    assert "data-season-box-doubt" in sec and "1 match à feuille de totaux incohérente" in t
    assert _row(sec, "buts") == "Buts 2 2,0 1 / 2", _row(sec, "buts")  # seulement les 2 buts de la feuille cohérente
    assert _row(sec, "arrets").startswith("Arrêts 5 5,0 1 / 2"), _row(sec, "arrets")
    assert _row(sec, "tirs").startswith("Tirs 8 4,0 2 / 2"), _row(sec, "tirs")  # autres colonnes comptées
    rec = _text(html[html.index('id="teamMatches"'):html.index('id="teamSeason"')])
    assert "1 match · 1 victoire" in rec and "buts 2 – 1" in rec, rec
    assert "1 match au score à vérifier (feuille de totaux incohérente) hors bilan" in rec, rec


def test_feuilles_coherentes_sans_reserve():
    html = _team_page([GOOD, GOOD])
    assert "data-season-box-doubt" not in html and "data-record-doubt" not in html
    sec = html[html.index('id="teamSeason"'):]
    assert _row(sec[:sec.index("</section>")], "buts") == "Buts 4 2,0 2 / 2"


def test_fiche_joueuse_dit_la_feuille_incoherente_p2_2432():
    """P2-2432 : la fiche de la gardienne (et des joueuses) de Granville donnait les valeurs de la feuille incohérente sans réserve."""
    from tests.test_agent_import_pipeline import _client
    from db import SessionLocal
    from models import Match, Player
    client = _client()
    team = f"Granville {uuid.uuid4().hex[:6]}"
    bad = _import(client, team, BAD.replace("Granville", team))
    with SessionLocal() as db:
        team_id = db.get(Match, bad).team_id
    client.post(f"/teams/{team_id}/players", data={"name": "Gardienne", "cap_number": "1"})
    with SessionLocal() as db:
        pid = db.query(Player).filter(Player.team_id == team_id, Player.cap_number == 1).one().id
    page = _text(client.get(f"/players/{pid}").text)
    assert "Feuille de totaux incohérente, valeurs telles qu’importées, à vérifier" in page, page[-3000:]
    assert "les gardiennes de" in page and "encaissent 3 buts sur la feuille" in page, page[-3000:]
    roster = client.get(f"/teams/{team_id}").text
    roster = _text(roster[roster.index('id="rosterTotals"'):].split("</section>")[0])
    assert "(dont 1 à feuille incohérente, à vérifier)" in roster, roster  # P2-2434
    team2 = f"Granville {uuid.uuid4().hex[:6]}"
    good = _import(client, team2, GOOD.replace("Granville", team2))
    with SessionLocal() as db:
        team_id2 = db.get(Match, good).team_id
    client.post(f"/teams/{team_id2}/players", data={"name": "Gardienne", "cap_number": "1"})
    with SessionLocal() as db:
        pid2 = db.query(Player).filter(Player.team_id == team_id2, Player.cap_number == 1).one().id
    assert "data-sheet-doubt" not in client.get(f"/players/{pid2}").text
    assert "data-roster-sheet-doubt" not in client.get(f"/teams/{team_id2}").text
