"""P1-2400 (sonde du passage 680) : tableau d'équipes de mi-temps du match entier (3 – 1) puis feuilles par joueuse « Q1.csv »
+ « Q2.csv » seulement (feuille partielle, totaux de « Q1.csv »). Le % d'arrêts « arrêts / (arrêts + buts de l'adversaire) »
mêlait les arrêts de Q1 aux buts du match entier (Granville 67 %, Lille 25 % au lieu de 100 % et 50 %), dans le comparatif,
le tableur feuille_equipes.csv et l'export ZIP ; le tableur et le README de l'export ne disaient pas la feuille partielle et
conseillaient même « utiliser ce fichier » comme statistiques du match."""
import io
import uuid
import zipfile

Q1 = "Equipe;Bonnet;Buts;Tirs;Arrets\nGranville;4;1;1;0\nGranville;1;0;0;2\nLille;9;0;1;0\nLille;1;0;0;1\n"
Q2 = "Equipe;Bonnet;Buts;Tirs;Arrets\nGranville;4;0;1;0\nGranville;1;0;0;1\nLille;9;1;1;0\nLille;1;0;0;3\n"
MT = "Statistique;Granville MT1;Granville MT2;Lille MT1;Lille MT2\nButs;3;0;1;0\n"
RATE = "Arrêts % (arrêts / (arrêts + buts de l'adversaire))"


def _match(client):
    r = client.post("/stats/import/new", files=[("files", ("equipes_mt.csv", MT.encode(), "text/csv"))],
                    data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "ajouter"},
                    files=[("files", ("Q1.csv", Q1.encode(), "text/csv")), ("files", ("Q2.csv", Q2.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    return mid


def test_tableur_feuille_partielle_taux_et_portee():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match(client)
    text = client.get(f"/matches/{mid}/feuille_equipes.csv").text
    assert f'"{RATE}",100,50' in text or f"{RATE},100,50" in text, text
    assert not any(line.startswith(f'"{RATE}"') and line.endswith(",67,25") for line in text.splitlines())
    assert "portée" in text and "Q1.csv" in text and "pas les totaux du match entier" in text


def test_export_zip_feuille_partielle_dite():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match(client)
    r = client.get(f"/matches/{mid}/analysis/export.zip")
    assert r.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    readme = zf.read(next(n for n in names if n.endswith("07_statistiques/README.txt"))).decode()
    box_line = next(line for line in readme.splitlines() if line.startswith("feuille_totaux_equipes.csv"))
    assert "partie du match seulement" in box_line and "utiliser ce fichier" not in box_line, box_line
    assert "pas les totaux du match entier" in next(line for line in readme.splitlines() if line.startswith("feuille_totaux.csv"))
    csv_teams = zf.read(next(n for n in names if n.endswith("feuille_totaux_equipes.csv"))).decode()
    assert "100,50" in csv_teams and "portée" in csv_teams
    report = zf.read(next(n for n in names if n.endswith("rapport_statistique.html"))).decode()
    assert "67 %" not in report and "25 %" not in report
