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


def test_tableur_feuille_equipes_signale_arrets_incoherents_p1_2413():
    """P1-2413 : le tableur feuille_equipes.csv (et feuille_totaux_equipes.csv de l'export) donnait « Arrêts %,63,50 » sans réserve."""
    from tests.test_agent_import_pipeline import _client
    client = _client()
    bad = client.get(f"/matches/{_match(client, BAD)}/feuille_equipes.csv").text
    assert any(line.startswith("à vérifier") and "non fiable" in line for line in bad.splitlines()), bad
    good = client.get(f"/matches/{_match(client, GOOD)}/feuille_equipes.csv").text
    assert "à vérifier" not in good, good


def test_controles_croises_equipe_dans_rapport_et_tableur_p2_2415():
    """P2-2415 : passes décisives > buts de l'équipe, exclusions provoquées > commises adverses : dits sur la page Statistiques
    (P1-1418) mais pas dans le rapport exporté ni le tableur, qui donnaient ces totaux sans réserve."""
    from tests.test_agent_import_pipeline import _client
    client = _client()
    text = ("Equipe;Bonnet;Buts;Tirs;Passes decisives;Exclusions provoquees;Exclusions\n"
            "Granville;4;2;4;5;3;0\nLille;9;1;6;0;0;1\n")
    mid = _match(client, text)
    report = client.get(f"/matches/{mid}/analysis/report.html").text
    assert 'id="boxSheetChecks"' in report and "passes décisives" in report and "exclusions provoquées" in report
    csv = client.get(f"/matches/{mid}/feuille_equipes.csv").text
    assert sum(line.startswith("à vérifier") for line in csv.splitlines()) >= 2, csv
