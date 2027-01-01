"""P1-2600 (suite de P1-2590, sonde 699 : périodes réglées à 7:00, tableau lu « Q2 7:44 ») : le temps de jeu des joueuses
est un temps écoulé calculé sur la durée réglée (une titulaire de toute la P1 comptait 7:00 même si la période dure plus) ;
quand le tableau lu contredit cette durée, les minutes ne sont plus mesurées (raison dite, +/- gardé) — rapport
statistique, tableurs du dossier ZIP et README de 07_statistiques (lacune 699 : le README ne disait rien)."""
import io
import os
import uuid
import zipfile

from analytics import events as ev
from analytics.cli import generate_report

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:00,A,4,entree,,0\n1,7:00,A,5,entree,,0\n1,7:00,B,7,entree,,0\n"
       "1,6:00,A,4,tir,but,60\n1,3:00,B,7,tir,but,240\n1,2:00,A,5,sortie,,300\n2,5:00,A,4,tir,but,500\n")
LONGER = {"period": 2, "clock": 464, "second": 93.1}


def test_helper_drops_minutes_keeps_plus_minus():
    rows, _ = ev.load_events(CSV, period_s=420)
    S = ev.compute(rows, None, {"A": "Granville", "B": "Lille"})
    assert S["joueuses"][("A", "4")]["minutes"] is not None
    pm = S["joueuses"][("A", "4")]["plus_moins"]
    assert ev.drop_minutes_if_length_contradicted(S, LONGER, 420)
    assert all(c["minutes"] is None for c in S["joueuses"].values())
    assert S["joueuses"][("A", "4")]["plus_moins"] == pm
    assert S["minutes_duree_contredite"] == {"period": 2, "clock": 464, "length": 420}
    # durée corrigée à 8:00 : le chrono lu 7:44 ne la contredit plus ; sans diagnostic : rien
    S2 = ev.compute(rows, None, {"A": "Granville", "B": "Lille"})
    assert not ev.drop_minutes_if_length_contradicted(S2, LONGER, 480)
    assert not ev.drop_minutes_if_length_contradicted(S2, None, 420)
    assert S2["joueuses"][("A", "4")]["minutes"] is not None


def test_report_says_minutes_not_measured():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), period_s=420,
                                   meta={"duree_contredite": LONGER})
    assert not errors
    note = html.split('id="minutesDureeContredite"')[1].split("</p>")[0]
    assert ("Temps de jeu des joueuses non mesuré (« – ») : le tableau lu par la vidéo affiche P2 7:44, plus que les "
            "périodes de 7:00 réglées") in note
    assert "le +/- (ordre des buts et des entrées / sorties) reste mesuré" in note
    cov = html.split("Temps de jeu, rotations</td>")[1].split("</tr>")[0]
    assert "Partiel" in cov and "minutes non mesurées" in cov
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"), period_s=420)
    assert "minutesDureeContredite" not in plain
    assert "Temps de jeu, rotations</td><td style=\"text-align:left;color:var(--good)\">● Mesuré" in plain


def test_export_zip_minutes_empty_and_readme(monkeypatch):
    import match_stats_routes as msr
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2600-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("actions.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Lille"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    real = msr._video_diag
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (420, None))

    def _zip():
        z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
        readme = z.read([n for n in z.namelist() if n.endswith("07_statistiques/README.txt")][0]).decode()
        players = z.read([n for n in z.namelist() if n.endswith("07_statistiques/statistiques_joueuses.csv")][0]).decode()
        return readme, players

    readme, players = _zip()
    assert "contredite par le tableau lu" not in readme
    line4 = [ln for ln in players.splitlines() if ln.startswith("Granville,4,")][0]
    assert line4.split(",")[2] != ""
    monkeypatch.setattr(msr, "_video_diag", lambda db, match, key: dict(LONGER) if key == "period_length_contradicted"
                        else real(db, match, key))
    readme, players = _zip()
    assert ("Durée de période réglée (7:00) contredite par le tableau lu par l’analyse vidéo (P2 7:44) : temps passé en "
            "tête et plus longue période sans marquer (rapport_statistique.html), minutes des joueuses (colonne "
            "« minutes » de statistiques_joueuses.csv vide) non mesurés") in readme, readme
    line4 = [ln for ln in players.splitlines() if ln.startswith("Granville,4,")][0]
    assert line4.split(",")[2] == "", line4
