"""P2-794 / P2-795 : tableau de totaux PAR ÉQUIPE importé avec un fichier d'actions. Avant : lu seulement pour contrôler
le score puis perdu sans un mot (score égal : rien dit) alors qu'importé AVANT les actions il restait affiché — le rapport
dépendait de l'ordre d'import. Maintenant enregistré tel quel (jamais converti en actions) et ses indicateurs comparés
aux actions codées, écarts dits « à vérifier » (rien n'est corrigé)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ACTIONS = ("periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:30,B,7,tir,arret\n"
           "1,06:00,B,5,exclusion,\n2,05:00,A,4,tir,but\n2,04:00,B,9,tir,but\n2,03:00,A,3,exclusion,\n")
SHEET = "Statistique;Rouen;Nice\nButs;2;1\nTirs;2;4\nExclusions;1;3\n"


def test_coding_gaps_pure():
    from analytics.events import load_events
    from analytics.team_sheet import coding_gaps, read_team_sheet
    from analytics.app_bridge import team_aliases
    sheet = read_team_sheet(SHEET, team_aliases("Rouen", "Nice"))
    events = load_events(ACTIONS)[0]
    gaps = coding_gaps(sheet, events, {"A": "Rouen", "B": "Nice"})
    assert gaps == ["Tirs : Nice 4 dans le tableau, 2 codés", "Exclusions commises : Nice 3 dans le tableau, 1 codé"]
    # type d'action absent du codage : jamais comparé (« 0 codé » serait faux)
    only_shots = [e for e in events if e["type"] == "tir"]
    assert all("Exclusions" not in g for g in coding_gaps(sheet, only_shots))
    # équipe sans aucune action codée : non comparée
    assert all("B " not in g for g in coding_gaps(sheet, [e for e in events if e["equipe"] == "A"]))


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2794-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _new(client, files):
    r = client.post("/stats/import/new", files=[("files", (n, t.encode(), "text/csv")) for n, t in files],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def _section(html):
    sec = html[html.index('id="tableauEquipes"'):]
    return sec[:sec.index("</section>")]


def test_sheet_kept_whatever_the_file_order():
    for files in ([("actions.csv", ACTIONS), ("equipes.csv", SHEET)], [("equipes.csv", SHEET), ("actions.csv", ACTIONS)]):
        client = _client()
        r = _new(client, files)
        html = client.get(r.headers["location"]).text
        assert "equipes.csv : tableau de totaux par équipe enregistré tel quel (score 2 – 1)" in html
        sec = _section(html)
        assert "Exclusions commises" in sec and 'id="tableauEquipesEcarts"' in sec
        assert "Tirs : Nice 4 dans le tableau, 2 codés" in sec
        match_id = int(r.headers["location"].split("/")[2])
        # les totaux du rapport restent ceux des actions : 2 tirs codés pour Nice, aucune action fabriquée
        assert client.get(f"/matches/{match_id}/statistiques.csv").text.count("\n") == 7
        assert client.get(f"/matches/{match_id}/tableau_equipes.csv").status_code == 200


def test_sheet_added_to_existing_coding_json():
    client = _client()
    r = _new(client, [("actions.csv", ACTIONS)])
    match_id = int(r.headers["location"].split("/")[2])
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("equipes.csv", SHEET.encode(), "text/csv"))],
                    headers={"accept": "application/json"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["evenements"] == 6 and data["tableau_equipes"]["B"]["exclusions"] == 3
    assert "enregistré tel quel" in data["tableau_equipes_note"]


def test_contradicting_sheets_not_saved_but_said():
    client = _client()
    other = "Statistique;Rouen;Nice\nButs;3;1\n"
    r = _new(client, [("actions.csv", ACTIONS), ("equipes.csv", SHEET), ("autre.csv", other)])
    html = client.get(r.headers["location"]).text
    assert "tableau de totaux par équipe non enregistré" in html and 'id="tableauEquipes"' not in html


def test_result_page_mentions_the_sheet_next_to_the_coding():
    client = _client()
    r = _new(client, [("actions.csv", ACTIONS), ("equipes.csv", SHEET)])
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/analysis/result").text
    note = html[html.index('id="teamSheetWithCoding"'):]
    note = note[:note.index("</p>")]
    assert "score 2 – 1 (tel qu’importé)" in note and "différent du score codé" not in note
    assert f'/matches/{match_id}/statistiques#tableauEquipes' in note


def test_export_readme_lists_the_gaps():
    import io
    import zipfile
    client = _client()
    r = _new(client, [("actions.csv", ACTIONS), ("equipes.csv", SHEET)])
    match_id = int(r.headers["location"].split("/")[2])
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    readme = next(z.read(n).decode() for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
    assert "écarts avec les actions codées" in readme and "Tirs : Nice 4 dans le tableau, 2 codés" in readme
    assert any(n.endswith("tableau_equipes_importe.csv") for n in z.namelist())
