"""P2-213 : le rapport statistique d'un match masculin affichait « Buteuse », « gardienne », « joueuses »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.cli import generate_report
from analytics.wording import masculinize_html, masculinize_text

CSV = """periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2
1,7:30,A,4,tir,but,jeu_place,4,10,
1,6:55,B,7,tir,arret,jeu_place,6,8,
2,5:00,B,7,tir,but,jeu_place,5,10,
"""


def test_phrases_agree_with_masculine_nouns():
    cases = {
        "Survoler un point pour la buteuse": "Survoler un point pour le buteur",
        "toutes les joueuses de l'équipe": "tous les joueurs de l'équipe",
        "de la gardienne adverse": "du gardien adverse",
        "d’une joueuse exclue pour": "d’un joueur exclu pour",
        "À la tireuse identifiée": "Au tireur identifié",
        "dont la tireuse est codée": "dont le tireur est codé",
        "une même joueuse peut être comptée deux fois": "un même joueur peut être compté deux fois",
        "JOUEUSES": "JOUEURS",
        # Mots qui ne désignent pas une joueuse : inchangés.
        "une passe décisive ; la ligne de joueuse rejetée": "une passe décisive ; la ligne de joueur rejetée",
    }
    for src, expected in cases.items():
        assert masculinize_text(src) == expected, src


def test_quoted_column_names_tags_and_scripts_are_untouched():
    assert masculinize_text("renseigner la colonne « gardienne » sur les tirs") == \
        "renseigner la colonne « gardienne » sur les tirs"
    html = '<th id="gardiennes" class="joueuse" title="vers la buteuse">Buteuse</th><script>var joueuse=1</script>'
    assert masculinize_html(html) == \
        '<th id="gardiennes" class="joueuse" title="vers le buteur">Buteur</th><script>var joueuse=1</script>'


def test_men_report_is_masculine_women_report_unchanged():
    men, _ = generate_report(CSV, team_names=("Nice", "Rivaux"), categorie="hommes")
    women, _ = generate_report(CSV, team_names=("Nice", "Rivales"), categorie="femmes")
    assert "Buteur" in men and "Buteuse" not in men and "gardienne" not in men.split("<style")[0].replace(
        "« gardienne »", "")
    assert "Buteuse" in women and "Buteur<" not in women
    # Les ancres de navigation restent valides (identifiants inchangés).
    assert men.count('id="gardiennes"') == women.count('id="gardiennes"')


def test_statistics_page_of_men_match_uses_masculine_wording():
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2213-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Men", "opponent": "Rivaux"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "Buteur" in html and "Buteuse" not in html
