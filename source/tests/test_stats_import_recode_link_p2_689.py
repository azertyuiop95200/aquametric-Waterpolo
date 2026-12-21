"""P2-689 : une ligne rejetée à l'import de stats ne pouvait être corrigée qu'en réimportant le fichier. Le rappel
propose maintenant « Coder à la main » : lien vers la page de codage pré-remplie (période, chrono, équipe, bonnet
seulement quand ils sont lisibles ; l'action reste à choisir, rien n'est ajouté automatiquement)."""
import os
import uuid
from html import unescape
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV_WITH_BAD = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
                "1,6:00,A,5,danse,but\n2,5:00,B,3,tir,arret\n3,4:30,Z,99,tir,but\n")


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2689-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _links(html, mid):
    import re
    return [parse_qs(urlsplit(unescape(h)).query)
            for h in re.findall(rf'href="(/matches/{mid}/codage\?[^"]+)"', html)]


def test_recode_links_prefill_only_safe_fields():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV_WITH_BAD.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    first = client.get(f"/matches/{mid}/statistiques?import=1").text
    assert "Coder à la main" in first  # aussi dans le bandeau immédiat
    page = client.get(f"/matches/{mid}/statistiques").text
    links = _links(page, mid)
    by_line = {q["ligne"][0].split(" : ")[0]: q for q in links}
    danse = by_line["m.csv, ligne 3"]
    assert danse["periode"] == ["1"] and danse["chrono"] == ["6:00"] and danse["equipe"] == ["A"]
    assert danse["bonnet"] == ["5"] and "danse" in danse["ligne"][0]
    bad_team = by_line["m.csv, ligne 5"]
    # Équipe « Z » et bonnet 99 illisibles : non repris (rien n'est deviné).
    assert "equipe" not in bad_team and "bonnet" not in bad_team and bad_team["periode"] == ["3"]
    # Liens d'aide à l'écran seulement.
    start = page.index("Coder ces actions à la main")
    assert 'class="noprint"' in page[page.rindex("<p", 0, start):start]


def test_coding_page_reads_prefill_params():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV_WITH_BAD.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{mid}/codage?periode=1&chrono=6:00&equipe=A&bonnet=5&ligne=x").text
    assert "URLSearchParams(location.search)" in html and "Ligne rejetée à l\\'import, à coder à la main" in html


def test_no_sink_no_effect():
    from analytics.app_bridge import merge_csv_files, rejected_row_for
    _, _, errors, _ = merge_csv_files([("m.csv", CSV_WITH_BAD)])
    assert errors and rejected_row_for(errors[0], None) is None
