"""P1-2163 (sonde 656 : `sonde_un_fichier_pause.py --duree 7 --tm-vide 10 --feuilles juste`) : journal codé en périodes de
8:00 importé, PUIS durée de période réglée à 7:00 : le but de Lille « P2 7:20 » (chrono invalide sous 7:00) disparaissait de
la liste des buts et du score codé de la page Statistiques sans un mot (``errors`` de ``generate_report`` ignoré)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n2,7:20,B,9,tir,but\n2,5:00,A,7,tir,but\n"


def test_rows_described_from_csv():
    from analytics.events import load_events
    import match_stats_routes as msr
    _, errors = load_events(CSV, period_s=420)
    assert msr.coding_rows_not_counted(CSV, errors, ("Granville", "Lille")) == [
        "P2 7:20 Lille #9 tir but — chrono invalide (période de 7:00)"]
    assert msr.coding_rows_not_counted(CSV, [], ("Granville", "Lille")) == []


def test_stats_page_says_row_not_counted_after_shorter_period():
    from fastapi.testclient import TestClient
    from analytics.events import parse_period_length
    from db import SessionLocal
    from main import app
    from match_stats_models import MatchStatSettings
    from models import Match
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p12163-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("match.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    html = client.get(f"/matches/{mid}/statistiques").text
    assert "codageLignesNonComptees" not in html  # périodes de 8:00 : ligne valide
    with SessionLocal() as db:
        m = db.get(Match, mid)
        row = db.query(MatchStatSettings).filter_by(match_id=mid).first()
        if row:
            row.period_s = parse_period_length("7")
        else:
            db.add(MatchStatSettings(match_id=mid, owner_id=m.owner_id, period_s=parse_period_length("7"), overtime_s=0))
        db.commit()
    html = client.get(f"/matches/{mid}/statistiques").text
    assert 'id="codageLignesNonComptees"' in html
    assert ("1 ligne du codage enregistré non comptée</b> (score, buts et statistiques calculés sans elle, rien "
            "n'est corrigé) : P2 7:20 Lille #9 tir but — chrono invalide (période de 7:00).") in html
    assert "régler la durée ou corriger la ligne dans « Coder le match »" in html
    import io
    import zipfile
    import match_stats_routes as msr
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w"):
        pass
    with SessionLocal() as db:
        msr.append_statistics_to_zip(buf, db, db.get(Match, mid), "export")
    readme = zipfile.ZipFile(buf).read("export/07_statistiques/README.txt").decode()
    assert ("evenements_codes.csv : 1 ligne non comptée par le rapport (score, buts et statistiques calculés sans elle, "
            "rien n'est corrigé) : P2 7:20 Lille #9 tir but — chrono invalide (période de 7:00).") in readme


def test_result_page_fragment():
    from jinja2 import Environment
    src = open("templates/analysis_result_clean_v2.html", encoding="utf-8").read()
    start = src.index("{% set nc = stats_summary.rows_not_counted %}")
    frag = src[start:src.index("{% set rj = stats_summary.last_import_rejected %}", start)]
    out = Environment().from_string(frag).render(stats_summary={
        "rows_not_counted": ["P2 7:20 Lille #9 tir but — chrono invalide (période de 7:00)"], "rows_not_counted_clock": True})
    assert ("1 ligne du codage enregistré non comptée (score, buts et statistiques calculés sans elle, rien n’est corrigé) : "
            "P2 7:20 Lille #9 tir but — chrono invalide (période de 7:00) — durée de période réglée plus courte que ce "
            "chrono : régler la durée ou corriger la ligne dans « Coder le match ».") in out
    assert Environment().from_string(frag).render(stats_summary={"rows_not_counted": []}).strip() == ""
