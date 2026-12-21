"""P1-716 : des TIRS rejetés à l'import (issue ambiguë « raté » : arrêté ou hors cadre ?) manquaient au nombre de tirs et
à la réussite sans que le rapport le dise autrement que « N lignes rejetées ». Rejets de tirs non marqués = réussite
SURESTIMÉE (sonde : 7 buts / 12 tirs affichés 70 % au lieu de 58 %). Le bandeau d'import (immédiat et rappel persistant)
et le README de l'export le disent maintenant, par équipe."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import app_bridge


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1716-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


CSV_SHOTS = ("periode,chrono,equipe,joueur,type,issue\n"
             "1,7:00,A,5,tir,but\n1,6:00,A,6,tir,rate\n1,5:00,A,7,tir,rate\n1,4:00,B,4,tir,arret\n"
             "1,3:00,A,8,tir,but\n1,2:00,B,9,tir raté,\n")
CSV_NO_SHOT = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,B,4,recuperation,\n"


def test_rejected_shots_counted_by_team():
    sink = {}
    token = app_bridge.REJECTED_ROWS.set(sink)
    try:
        _, rows, errors, _ = app_bridge.merge_csv_files([("m.csv", CSV_SHOTS.encode())])
    finally:
        app_bridge.REJECTED_ROWS.reset(token)
    assert len(rows) == 3 and len(errors) == 3
    assert app_bridge.rejected_shots(errors, sink) == {"A": {"tirs": 2, "non_marques": 2, "bonnets_non_marques": ["6", "7"]},
                                                       "B": {"tirs": 1, "non_marques": 1, "bonnets_non_marques": ["9"]}}


def test_goal_row_rejected_for_another_reason_is_a_shot_but_not_missed():
    sink = {}
    token = app_bridge.REJECTED_ROWS.set(sink)
    try:
        _, _, errors, _ = app_bridge.merge_csv_files(
            [("m.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,6,tir cadre,\n")])
    finally:
        app_bridge.REJECTED_ROWS.reset(token)
    assert app_bridge.rejected_shots(errors, sink) == {"A": {"tirs": 1, "non_marques": 0}}


def _import(client, text):
    r = client.post("/stats/import/new", files=[("files", ("match.csv", text.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def test_import_banner_and_reminder_say_shooting_rate_is_overestimated():
    client = _client()
    loc = _import(client, CSV_SHOTS)
    for url in (loc, loc.split("?")[0]):  # bandeau immédiat, puis rappel persistant après rechargement
        html = client.get(url).text
        assert 'id="rejectedShots"' in html, url
        part = html[html.index('id="rejectedShots"'):][:600]
        assert "Dont 3 tirs (Lyon 2, Nice 1)" in part and "SURESTIMÉE" in part, part
    match_id = int(loc.split("/matches/")[1].split("/")[0])
    from match_stats_routes import _last_import_text
    from db import SessionLocal
    from models import Match
    db = SessionLocal()
    try:
        text = _last_import_text(db.get(Match, match_id))
    finally:
        db.close()
    assert "Dont 3 tirs" in text and "surestimée" in text


def test_no_shot_rejected_no_warning():
    client = _client()
    loc = _import(client, CSV_NO_SHOT)
    assert 'id="rejectedShots"' not in client.get(loc).text
    assert 'id="rejectedShots"' not in client.get(loc.split("?")[0]).text


# P1-716 (b) : la réussite au tir SURESTIMÉE est dite sur place (Comparatif, Points clés), avec la valeur en comptant
# les tirs non marqués rejetés ; plus rien dès que le codage a changé depuis l'import (tirs peut-être recodés).

def test_report_marks_overestimated_rate_with_corrected_value():
    from analytics.cli import generate_report
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,6,tir,arret\n1,5:00,A,8,tir,but\n" \
           "1,4:00,B,4,tir,but\n"
    html, _ = generate_report(text, team_names=("Lyon", "Nice"), meta={"tirs_non_marques_rejetes": {"A": 2}})
    cmp = html[html.index('<section id="comparatif">'):]
    cmp = cmp[:cmp.index('</section>')]
    assert "Réussite au tir % (surestimée : tirs rejetés)" in cmp and "Tirs (sans les tirs rejetés)" in cmp
    note = cmp[cmp.index('rejectedShotsNote'):]
    assert "Réussite au tir de Lyon surestimée : 2 tirs non marqués rejetés" in note
    assert "2/5 = 40 %" in note and "2/3 = 67 %" in note, note[:400]
    keys = html[html.index('<section id="cles">'):]
    assert 'rejectedShotsPoint' in keys[:keys.index('</section>')]
    assert "Réussite au tir de Nice" not in html


def test_report_unchanged_without_rejected_shots():
    from analytics.cli import generate_report
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,6,tir,arret\n"
    for meta in (None, {"tirs_non_marques_rejetes": {}}, {"tirs_non_marques_rejetes": {"A": "x"}}):
        html, _ = generate_report(text, team_names=("Lyon", "Nice"), meta=meta)
        assert "surestimée" not in html and "rejectedShots" not in html


def test_stats_page_says_overestimated_until_coding_changes():
    client = _client()
    loc = _import(client, CSV_SHOTS)
    match_id = int(loc.split("/matches/")[1].split("/")[0])
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "Réussite au tir de Lyon surestimée : 2 tirs non marqués rejetés" in html
    assert "2/4 = 50 %" in html  # 2 buts sur 2 tirs affichés 100 %
    assert "Réussite au tir de Nice" not in html  # 0 but : 0 % reste 0 %, rien de surestimé
    players = html[html.index('id="rejectedShotsPlayers"'):][:500]
    assert "Lyon : n°6, n°7" in players and "Nice : n°9" in players and "surestimée" in players, players
    from db import SessionLocal
    from match_stats_routes import _coding
    db = SessionLocal()
    try:
        coding = _coding(db, match_id)
        coding.revision += 1  # codage modifié depuis l'import : les tirs ont pu être recodés
        db.commit()
    finally:
        db.close()
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "surestimée : " not in html and 'id="rejectedShotsPlayers"' not in html


def test_players_note_counts_repeated_caps_and_escapes():
    from analytics.cli import generate_report
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,A,6,tir,arret\n"
    html, _ = generate_report(text, team_names=("Lyon", "Nice"),
                              meta={"bonnets_tirs_rejetes": {"A": ["6", "6", "<b>"]}})
    note = html[html.index('id="rejectedShotsPlayers"'):][:400]
    assert "n°6 (2 tirs)" in note and "&lt;b&gt;" in note and "<b>" not in note.split("</p>")[0]
