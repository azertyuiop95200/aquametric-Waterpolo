"""P2-625 : mise en page du rapport statistique.
- à 360 px le menu « Exporter » (calé à droite) sortait par la gauche de l'écran : liens illisibles ;
- sur ordinateur (900–1280 px) le tableau « Couverture » (colonne sans retour à la ligne) et les tableaux par période
  (10 colonnes dans une demi-largeur) faisaient défiler toute la page horizontalement (vérifié dans Chromium)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import report


def test_report_css_never_scrolls_page_horizontally():
    css = report.CSS
    assert "margin:18px 0;overflow-x:auto}" in css            # une section trop large défile seule
    assert ".grid2>*{min-width:0;overflow-x:auto}" in css      # idem pour une colonne de grille
    assert "section,.grid2>*{overflow:visible}" in css         # impression : rien n'est coupé


def test_stats_export_menu_left_aligned_on_mobile_and_offers_excel_box_sheet():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2625-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "equipe,bonnet,buts,tirs,exclusions\nA,4,3,6,1\nB,5,1,4,2\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{match_id}/statistiques").text
    # P2-679 : calé à gauche du BOUTON, le menu sortait par la droite à 390 px (bouton en bout de ligne) → sur petit
    # écran il est calé sur la barre de liens (positionnée), jamais sur le bouton.
    assert ("@media(max-width:700px){.stats-export-details{position:static!important}"
            ".stats-export-menu{left:28px!important;right:auto!important;max-width:calc(100vw - 56px)!important}}") in page
    assert '<div class="noprint" style="position:relative;' in page
    assert '<details class="stats-export-details" style="position:relative">' in page
    assert 'class="stats-export-menu"' in page
    assert f'/matches/{match_id}/feuille_equipes.csv?excel=1' in page
    assert 'Couverture des 12 familles' not in page or 'white-space:normal' in page


def test_quality_table_values_visible_on_mobile():
    """P2-626 : à 360 px les valeurs du tableau « Qualité des données » (alignées à droite, sans retour à la ligne,
    tableau élargi par « 2, 3, 4 — score et statistiques partiels ») sortaient de l'écran : seuls les libellés restaient."""
    css = report.CSS
    assert "table.kv td{text-align:left;white-space:normal}" in css
    import inspect
    src = inspect.getsource(report)
    assert '<h2>Qualité des données et méthode</h2><table class="kv">' in src
    assert "<h3>Suivi vidéo</h3><table class=\"kv\">" in src
