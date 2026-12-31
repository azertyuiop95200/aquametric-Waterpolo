"""P3-2414 (sonde du passage 681) : tableau d'équipes « Arrêts 9 / 5 » pour 4 tirs de Lille : le contrôle était écrit avec le code
interne des équipes (« équipe A : 9 arrêts + 1 buts adverses … de l'équipe B ») dans le rapport exporté et dans l'avis d'import,
alors que la page Statistiques écrit les noms (P3-1561)."""
import uuid

TABLE = "Statistique;Granville;Lille\nButs;3;1\nTirs;10;4\nArrets;9;5\n"


def test_controle_tableau_equipes_avec_les_noms():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    opp = f"Lille {uuid.uuid4().hex[:5]}"
    r = client.post("/stats/import/new", files=[("files", ("equipes.csv", TABLE.encode(), "text/csv"))],
                    data={"team_name": "Granville", "opponent": opp, "category": "Women"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    report = client.get(f"/matches/{mid}/analysis/report.html").text
    assert "Granville : 9 arrêts" in report and f"tirs de {opp}" in report, report[-2000:]
    assert "équipe A :" not in report and "l'équipe B" not in report and "l&#39;équipe B" not in report
    banner = client.get(r.headers["location"]).text
    assert 'id="teamSheetChecks"' in banner and "Granville : 9 arrêts" in banner
