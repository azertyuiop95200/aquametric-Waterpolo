"""P1-348 : rapport statistique d'un match dont la seule donnée est une feuille de totaux par joueuse (ex. lien YouTube +
feuille officielle). La couverture des 12 familles affichait « Buts et score ○ Non mesuré », « Tirs… ○ Non mesuré »,
« Fautes, exclusions… ○ Non mesuré » au-dessus d'un en-tête « 5 – 3 » et d'un comparatif tirés de cette feuille. Ces
familles sont maintenant « Partiel », en nommant la feuille et ce qui manque ; les autres restent « Non mesuré »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import advanced
from analytics.cli import generate_report

SHEET_ROWS = [{'equipe': 'A', 'joueur': '4', 'nom': 'Alice', 'buts': 3, 'tirs': 6, 'exclusions': 1},
              {'equipe': 'B', 'joueur': '5', 'nom': 'Chloe', 'buts': 1, 'exclusions': 2}]


def _status(rows):
    return {r['famille']: r for r in rows}


def test_box_columns_make_uncoded_families_partial_and_named():
    cov = _status(advanced.with_box_sheet(advanced.coverage([]), SHEET_ROWS))
    for fam in ('Buts et score', 'Tirs, cadrage, conversion', 'Fautes, exclusions, penalties'):
        assert cov[fam]['statut'] == 'Partiel', fam
        assert cov[fam]['prerequis'].startswith('Feuille de totaux importée')
        assert 'manque : codage action par action' in cov[fam]['prerequis']
    assert 'exclusions commises' in cov['Fautes, exclusions, penalties']['prerequis']
    # Colonnes absentes de la feuille : toujours non mesuré.
    for fam in ('Passes, réussite, réseau', 'Possessions, pertes, durée', 'Gardiennes, arrêts, relances',
                'Temps de jeu, rotations', 'Distances, vitesses, charge'):
        assert cov[fam]['statut'] == 'Non mesuré', fam
    assert advanced.with_box_sheet(advanced.coverage([]), []) == advanced.coverage([])


def test_coded_families_are_never_mixed_with_the_sheet():
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,7:00,B,5,tir,arret\n1,6:00,A,4,tir,hors_cadre\n"
    html_cov, _ = generate_report(csv, team_names=('A', 'B'), box_rows=SHEET_ROWS)
    plain, _ = generate_report(csv, team_names=('A', 'B'))
    start = html_cov.find('<section id="couverture">')
    end = html_cov.find('</section>', start)
    p_start = plain.find('<section id="couverture">')
    # Tirs codés : familles « tir » identiques avec ou sans feuille ; seules les exclusions (non codées) changent.
    sec, psec = html_cov[start:end], plain[p_start:plain.find('</section>', p_start)]
    assert sec != psec and 'Feuille de totaux importée : exclusions commises' in sec
    assert 'Feuille de totaux importée : buts' not in sec and 'Feuille de totaux importée : tirs' not in sec


def test_stats_page_of_youtube_match_with_only_a_box_sheet(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1348-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "", "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    sheet = "equipe,bonnet,nom,buts,tirs,exclusions\nGranville,4,Alice,3,6,1\nRivales,5,Chloe,1,4,2\n"
    j = client.post(f"/matches/{match_id}/codage/import", files={"files": ("feuille.csv", sheet.encode(), "text/csv")},
                    data={"mode": "remplacer"}, headers={"accept": "application/json"}).json()
    assert j["feuille_joueuses"] == 2
    html = client.get(f"/matches/{match_id}/statistiques").text
    sec = html[html.find('<section id="couverture">'):]
    sec = sec[:sec.find('</section>')]
    assert sec.count('◐ Partiel') == 3 and 'Feuille de totaux importée : buts par joueuse' in sec


def test_empty_player_table_replaced_by_a_sentence_p3_98():
    html, _ = generate_report("", team_names=('A', 'B'), box_rows=SHEET_ROWS)
    sec = html[html.find('<section id="joueuses">'):]
    sec = sec[:sec.find('</section>')]
    assert 'id="joueusesNonCodees"' in sec and '<table' not in sec and 'Temps de jeu et +/- indisponibles' not in sec
    coded, _ = generate_report("periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n", team_names=('A', 'B'))
    sec = coded[coded.find('<section id="joueuses">'):]
    assert 'id="joueusesNonCodees"' not in sec[:sec.find('</section>')] and '<table class="sortable">' in sec


def test_key_points_from_box_sheet_only_p2_323():
    from analytics import box_score
    names = {'A': 'Granville', 'B': 'Rivales'}
    rows = [{'equipe': 'A', 'joueur': '4', 'nom': 'Alice', 'buts': 3, 'tirs': 6},
            {'equipe': 'A', 'joueur': '7', 'buts': 2, 'tirs': 3},
            {'equipe': 'B', 'joueur': '5', 'buts': 2, 'tirs': 4}, {'equipe': 'B', 'joueur': '9', 'buts': 2, 'tirs': 5}]
    pts = box_score.key_points(rows, names)
    assert pts[0] == "Meilleure buteuse Granville : #4 Alice (3 buts sur les 5 de l'équipe)."
    assert pts[1] == "Meilleures buteuses Rivales : #5, #9 (2 buts chacune sur les 4 de l'équipe)."
    assert pts[2].startswith('Réussite au tir : Granville 56 % (5/9), Rivales 44 % (4/9).')
    assert box_score.key_points(rows, names, masculine=True)[0].startswith('Meilleur buteur Granville')
    # Une ligne sans buts : meilleure buteuse et réussite de cette équipe non établies.
    partial = rows[:1] + [{'equipe': 'A', 'joueur': '7', 'tirs': 3}]
    assert box_score.key_points(partial, names) == []


def test_stats_page_key_points_use_the_sheet(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2323-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "equipe,bonnet,buts,tirs\nA,4,3,6\nA,7,2,3\nB,5,1,4\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/statistiques").text
    assert "Pas assez de données codées" not in html
    assert "Meilleure buteuse Granville : #4 (3 buts sur les 5 de l'équipe)." in html and "Granville 56 % (5/9)" in html


def test_mens_match_box_sections_are_masculine():
    """Régression : sections ajoutées après le rapport accordées par services/match_wording_middleware."""
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p399-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "equipe,bonnet,buts,tirs\nA,4,3,6\nA,7,2,3\nB,5,1,4\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Men", "opponent": "Rivaux"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    html = client.get(f"/matches/{match_id}/statistiques").text
    box = html[html.find('id="feuilleTotaux"'):]
    assert "Totaux par joueur " in box and "joueuse" not in box
    cmp = html[html.find('id="cmpFeuille"'):]
    assert "lignes de joueurs" in cmp[:cmp.find('</div>')]
    assert "Meilleur buteur Granville : #4 (3 buts sur les 5 de l'équipe)." in html
