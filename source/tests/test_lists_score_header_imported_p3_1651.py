"""P3-1651 (lacune du passage 603) : l'en-tête de colonne « Score codé » des listes de matchs (« Vos matchs », « Mon
équipe », fiche d'équipe) était aussi affiché quand le score vient d'une feuille de totaux ou d'un tableau d'équipes
importé (aucun but codé). L'en-tête devient « Score codé / importé » dès qu'un score de la liste est importé ;
inchangé (« Score codé ») quand tous les scores viennent du codage."""
import re
import uuid


def test_en_tete_score_importe_puis_code_seul():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    events = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    client.post("/stats/import/new", files=[("files", ("codage.csv", events.encode(), "text/csv"))],
                data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    html = client.get("/matches").text
    assert "<th>Score codé</th>" in html and "Score codé / importé" not in html
    assert '#matchesTable td:nth-child(4)::before{content:"Score codé : "}' in html
    opp = f"Lille {uuid.uuid4().hex[:6]}"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": opp,
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("bilan.csv", f"Statistique;Granville;{opp}\nButs;0;1\nTirs;14;9\n".encode(),
                                      "text/csv"))])
    assert r.status_code == 303, r.text
    html = client.get("/matches").text
    assert "<th>Score codé / importé</th>" in html and "<th>Score codé</th>" not in html
    assert '#matchesTable td:nth-child(4)::before{content:"Score codé / importé : "}' in html
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        team_id = db.get(Match, mid).team_id
    page = client.get(f"/teams/{team_id}").text
    assert 'id="teamMatches"' in page and "<th>Score codé / importé</th>" in page


def test_gabarits_en_tete_conditionnel():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "templates"
    for name in ("matches.html", "my_team.html", "team_detail.html"):
        t = (root / name).read_text(encoding="utf-8")
        assert "<th>Score codé</th>" not in t and "{{ score_head }}" in t, name
        assert "'Score codé / importé' if" in t, name
