"""P2-208 : la lecture tactique ignorait le codage / fichier de stats (« Données insuffisantes » sur un match codé)."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from analytics.app_bridge import coding_summary
from services.rating_labels import install_rating_labels

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
TACTICAL = {"confidence": "INSUFFICIENT DATA", "event_count": 0, "explicit_phase_count": 0}

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:30,A,5,tir,but,superiorite
1,6:10,A,7,tir,arret,superiorite
1,5:00,A,9,tir,but,superiorite
1,4:00,B,3,tir,hors_cadre,
1,3:00,B,4,tir,but,contre_attaque
1,2:00,A,5,tir,arret,
"""


def _render(summary):
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    install_rating_labels(env)
    return env.get_template("tactical_summary.html").render(snapshot={"tactical": TACTICAL}, stats_summary=summary,
                                                             match={"id": 3})


def test_coded_situations_counted_per_team():
    s = coding_summary(CSV, names={"A": "Granville", "B": "Rouen"})
    rows = {r["situation"]: r["teams"] for r in s["situations"]}
    assert s["situations_coded"] is True
    assert rows["superiorite"]["A"] == {"tirs": 3, "buts": 2, "possessions": 0, "pct": 66.7}
    assert rows["superiorite"]["B"]["tirs"] == 0
    assert rows["contre_attaque"]["B"]["buts"] == 1
    assert rows["jeu_place"]["A"]["tirs"] == 1 and rows["jeu_place"]["B"]["tirs"] == 1
    assert "inferiorite" not in rows  # rien de codé : pas de ligne de zéros inventée


def test_tactical_section_shows_coded_situations():
    s = coding_summary(CSV, names={"A": "Granville", "B": "Rouen"})
    s["names"] = {"A": "Granville", "B": "Rouen"}
    html = _render(s)
    assert "tacticalCodedSituations" in html and "Supériorité (6c5)" in html
    assert "2 / 3 (66,7 %)" in html and "Granville" in html
    assert "tacticalSituationsUncoded" not in html
    assert "0 / 0" not in html  # situation non jouée par une équipe : « — », pas une fausse réussite


def test_goals_only_sheet_never_invents_shots():
    csv = "periode,chrono,equipe,joueur,type,issue,situation\n" + "".join(
        f"1,{7 - i}:00,A,{i + 2},tir,but,superiorite\n" for i in range(3))
    s = coding_summary(csv)
    sup = next(r for r in s["situations"] if r["situation"] == "superiorite")["teams"]["A"]
    assert sup["buts"] == 3 and sup["tirs"] is None and sup["pct"] is None
    assert "3 / ?" in _render(s)


def test_situation_column_never_coded_is_flagged():
    s = coding_summary("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:00,B,4,tir,arret\n")
    assert s["situations_coded"] is False
    assert "tacticalSituationsUncoded" in _render(s)


def test_no_coding_no_section():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    install_rating_labels(env)
    html = env.get_template("tactical_summary.html").render(snapshot={"tactical": TACTICAL})
    assert "tacticalCodedSituations" not in html


def test_result_page_reads_coded_situations_end_to_end():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    email = f"p2208-{uuid.uuid4().hex[:10]}@example.com"
    assert client.post("/register", data={"name": "T", "email": email, "password": "password123"},
                       follow_redirects=False).status_code == 303
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://www.youtube.com/watch?v=abc", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("q1.csv", CSV.encode(), "text/csv")},
                    data={"mode": "remplacer"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{match_id}/analysis/result").text
    assert 'id="tacticalCodedSituations"' in html and "2 / 3 (66,7 %)" in html
    portable = client.get(f"/matches/{match_id}/analysis/report.html")
    assert portable.status_code == 200 and 'id="tacticalCodedSituations"' in portable.text
