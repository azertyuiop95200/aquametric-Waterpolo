"""P1-2411 (sonde du passage 681) : feuille par joueuse dont la gardienne de Granville a 5 arrêts + 3 buts encaissés (8 tirs subis)
alors que Lille n'a que 6 tirs et 1 but. Le rapport statistique le signale (« % d'arrêts non fiable », P1-1414 / P2-494), mais le
rapport exporté (report.html, partagé hors du site) affichait « Arrêts % 63 % » sans aucune réserve."""
import uuid

BAD = "Equipe;Bonnet;Buts;Tirs;Arrets;Buts encaisses\nGranville;4;2;4;0;0\nGranville;1;0;0;5;3\nLille;9;1;6;0;0\nLille;1;0;0;2;2\n"
GOOD = "Equipe;Bonnet;Buts;Tirs;Arrets;Buts encaisses\nGranville;4;2;4;0;0\nGranville;1;0;0;5;1\nLille;9;1;6;0;0\nLille;1;0;0;2;2\n"


def _match(client, text):
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", text.encode(), "text/csv"))],
                    data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def test_rapport_exporte_signale_arrets_incoherents():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match(client, BAD)
    for path in (f"/matches/{mid}/analysis/report.html", f"/matches/{mid}/analysis/result"):
        text = client.get(path).text
        assert 'id="boxSheetChecks"' in text, path
        assert "tirs subis" in text and "non fiable" in text, path
        assert "buts encaissés par les gardiennes 3" in text, path


def test_feuille_coherente_sans_reserve():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match(client, GOOD)
    assert 'id="boxSheetChecks"' not in client.get(f"/matches/{mid}/analysis/report.html").text
