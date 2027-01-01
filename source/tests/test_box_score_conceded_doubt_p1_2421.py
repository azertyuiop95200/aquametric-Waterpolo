"""P1-2421 / P3-2422 (sonde du passage 682) : feuille par joueuse où les gardiennes de Granville encaissent 3 buts alors que Lille
n'en marque que 1 : l'en-tête de la page Statistiques (et du rapport statistique de l'export) donnait « 2 – 1 feuille de totaux »
et « Score final 2 – 1, d'après la feuille importée » sans réserve, et le contrôle de la feuille proposait « but dans le but
vide ? », qui n'explique que l'écart inverse."""
from tests.test_report_saves_checks_p1_2411 import BAD, GOOD, _match


def test_score_feuille_a_verifier_si_plus_de_buts_encaisses():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    text = client.get(f"/matches/{_match(client, BAD)}/statistiques").text
    assert 'id="scoreFeuilleDoute"' in text, text[:3000]
    assert "les gardiennes de Granville encaissent 3 buts sur la feuille" in text
    assert "n&#x27;en marque que 1" in text or "n'en marque que 1" in text
    assert "feuille de totaux · à vérifier" in text
    assert "chaque but encaissé est un but de" in text  # P3-2422 : piste du contrôle selon le sens de l'écart


def test_feuille_coherente_score_sans_reserve():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    text = client.get(f"/matches/{_match(client, GOOD)}/statistiques").text
    assert 'id="scoreFeuilleDoute"' not in text and "· à vérifier" not in text


def test_moins_de_buts_encaisses_garde_la_piste_but_vide():
    from analytics import box_score
    rows = [{"equipe": "A", "bonnet": "4", "buts": 2}, {"equipe": "A", "bonnet": "1", "buts_encaisses": 0},
            {"equipe": "B", "bonnet": "9", "buts": 1}]
    notes = box_score.conceded_checks(rows, {"A": "Granville", "B": "Lille"})
    assert any("but dans le but vide" in n for n in notes), notes


def test_bandeau_page_du_match_dit_le_score_a_verifier():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    bad = client.get(f"/matches/{_match(client, BAD)}").text
    assert "data-box-scope" in bad and "à vérifier : les gardiennes de Granville encaissent 3 buts" in bad
    good = client.get(f"/matches/{_match(client, GOOD)}").text
    assert "encaissent" not in good


def test_page_resultat_et_rapport_exporte_disent_le_score_a_verifier():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match(client, BAD)
    assert 'id="heroScoreConcededDoubt"' in client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="boxConcededDoubt"' in client.get(f"/matches/{mid}/analysis/report.html").text
    good = _match(client, GOOD)
    assert "ConcededDoubt" not in client.get(f"/matches/{good}/analysis/result").text


def test_liste_des_matchs_dit_le_score_a_verifier_p2_2423():
    """P2-2423 : « Vos matchs » donnait « 2 – 1 » (buts de la feuille) sans réserve pour la feuille incohérente."""
    from tests.test_agent_import_pipeline import _client
    client = _client()
    bad, good = _match(client, BAD), _match(client, GOOD)
    listing = client.get("/matches").text

    def row(mid):
        r = listing[listing.find(f"/matches/{mid}/analysis/result"):]
        return r[:r.find("</tr>")]
    assert "data-score-doubt" in row(bad), row(bad)
    assert "data-score-doubt" not in row(good)


def test_comparatif_dit_les_arrets_a_verifier_p2_2424():
    """P2-2424 : le comparatif d'équipes de la page Statistiques donnait « Arrêts % 63 % » sans réserve (contrôle en fin de rapport)."""
    from tests.test_agent_import_pipeline import _client
    client = _client()
    bad = client.get(f"/matches/{_match(client, BAD)}/statistiques").text
    assert 'id="cmpFeuilleControles"' in bad and "non fiable" in bad.split('id="cmpFeuilleControles"')[1][:900]
    good = client.get(f"/matches/{_match(client, GOOD)}/statistiques").text
    assert 'id="cmpFeuilleControles"' not in good


def test_report_json_dit_le_score_a_verifier_p2_2425():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    bad = client.get(f"/matches/{_match(client, BAD)}/report.json").json()["coded_stats"]
    assert "encaissent 3 buts" in bad.get("score_a_verifier", ""), bad
    good = client.get(f"/matches/{_match(client, GOOD)}/report.json").json()["coded_stats"]
    assert "score_a_verifier" not in good


def test_export_readme_dit_le_score_a_verifier_p1_2475():
    """P1-2475 : le README de 07_statistiques présentait la feuille incohérente sans réserve."""
    import io
    import zipfile
    from tests.test_agent_import_pipeline import _client
    client = _client()

    def readme(text):
        z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{_match(client, text)}/analysis/export.zip").content))
        return z.read([n for n in z.namelist() if n.endswith("07_statistiques/README.txt")][0]).decode()
    bad = readme(BAD)
    line = [x for x in bad.splitlines() if x.startswith("feuille_totaux.csv :")][0]
    assert "— à vérifier : les gardiennes de Granville encaissent 3 buts sur la feuille" in line
    assert "(rien n'est corrigé)" in line
    assert "encaissent" not in readme(GOOD)
