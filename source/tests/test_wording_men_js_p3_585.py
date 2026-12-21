"""P3-585 : textes écrits par JavaScript sur les pages d'un match masculin (tableau des actions de la page de codage,
messages, invites prompt / confirm) accordés au masculin comme le HTML serveur.

``static/wording-men.js`` est un port de ``analytics.wording.masculinize_text`` : sa sortie doit être IDENTIQUE à celle
de Python sur toutes les chaînes du dépôt qui contiennent un mot accordé (gabarits + scripts) et sur des cas limites.
Le middleware n'injecte le script que sur les pages HTML d'un match masculin."""
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

from analytics.wording import masculinize_text
from services.match_wording_middleware import inject_men_script, masculinize_page

SRC = Path(__file__).resolve().parents[1]
JS = SRC / "static" / "wording-men.js"
WORDS = re.compile(r"joueuse|gardienne|passeuse|buteuse|tireuse|défenseuse|attaquante|ailière|remplaçante|partenaire|"
                   r"fautive|provocatrice|émettrice|receveuse|exclue", re.I)

EDGE = [
    "passeuse décisive #7 retirée : pas de passe décisive sur penalty",
    "Bonnet de la joueuse pour cette action (vide = aucun) :",
    "joueuse #4 qui a provoqué retirée", "gardienne retirée", "Relance gardienne réussie",
    "Passeuse décisive (n° bonnet, vide si aucune ou inconnue) ?", "Bonnet de la gardienne adverse (vide si inconnue) ?",
    "Toutes les joueuses", "toutes les JOUEUSES", "LA GARDIENNE", "La Gardienne", "une joueuse exclue",
    "la joueuse est exclue", "la joueuse n’est pas identifiée", "l'équipe fautive", "quelle équipe est fautive ?",
    "la fautive", "Fautive", "la rentrée de l'exclue", "la rentrée de l&#39;exclue",
    "#11 – exclue pour le reste du match", "Alpha #4, exclue à P4 03:09", "alors qu'elle est exclue à P2",
    "colonne « gardienne » du fichier", "« joueuse »", "de la passeuse", "À la gardienne", "à la tireuse la plus dangereuse",
    "aucune passeuse codée", "première buteuse", "cette joueuse", "les joueuses seules", "joueuses-types", "sous-joueuse",
    "défenseuses", "partenaire libre", "une partenaire libre", "joueuses comptées", "Quelle joueuse ?", "",
    "émettrice / receveuse", "provocatrice de la faute", "fautives", "réceptrices", "joueuse2", "gardienneX",
    "11.3 joueuses suivies par image en moyenne.", "la joueuse suivie",  # P3-636
]


def _repo_strings():
    out = set()
    for path in list((SRC / "templates").glob("*.html")) + list((SRC / "static").glob("*.js")):
        if path.name == "wording-men.js":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"'([^'\n]{1,300})'|\"([^\"\n]{1,300})\"|>([^<>\n]{1,300})<", text):
            s = next(g for g in m.groups() if g is not None)
            if WORDS.search(s):
                out.add(s)
    return sorted(out)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_js_port_matches_python_on_all_repo_strings(tmp_path):
    cases = EDGE + _repo_strings()
    assert len(cases) > 100
    data = tmp_path / "cases.json"
    data.write_text(json.dumps(cases), encoding="utf-8")
    script = ("const m=require(process.argv[1]);const c=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8'));"
              "process.stdout.write(JSON.stringify(c.map(m.masculinizeText)));")
    out = subprocess.run(["node", "-e", script, str(JS), str(data)], capture_output=True, text=True, timeout=60, check=True)
    got = json.loads(out.stdout)
    diffs = [(c, masculinize_text(c), g) for c, g in zip(cases, got) if masculinize_text(c) != g]
    assert not diffs, diffs[:10]
    assert got[0] == "passeur décisif #7 retirée : pas de passe décisive sur penalty"
    assert got[1] == "Bonnet du joueur pour cette action (vide = aucun) :"


def test_script_injected_before_body_end():
    html = "<html><body><p>la joueuse</p></body></html>"
    out = inject_men_script(masculinize_page(html))
    assert "<p>le joueur</p>" in out
    assert out.index('<script src="/static/wording-men.js') < out.index("</body>")
    assert inject_men_script("<p>la joueuse</p>") == "<p>la joueuse</p>"  # fragment : rien d'injecté
    assert inject_men_script(out) == out  # jamais deux fois


def _client_with_match(category):
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "Coach", "email": f"p3585-{uuid.uuid4().hex[:10]}@example.com",
                              "password": "password123"})
    r = c.post("/stats/import/new", files=[("files", ("a.csv", b"equipe;nom;buts\nA;Dupont;2\n", "text/csv"))],
               data={"team_name": f"Metz {uuid.uuid4().hex[:6]}", "category": category, "opponent": "Nice"},
               follow_redirects=False)
    assert r.status_code == 303, r.text
    return c, int(r.headers["location"].split("/matches/")[1].split("/")[0])


def test_men_match_pages_load_script_women_do_not():
    c, mid = _client_with_match("Men")
    page = c.get(f"/matches/{mid}/codage")
    assert page.status_code == 200
    assert page.text.count("/static/wording-men.js") == 1
    assert c.get("/static/wording-men.js").status_code == 200
    c, mid = _client_with_match("Women")
    assert "/static/wording-men.js" not in c.get(f"/matches/{mid}/codage").text
