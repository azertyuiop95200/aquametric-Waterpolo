"""P2-383 : le rapport statistique imprimé (Ctrl+P / « Enregistrer en PDF ») perdait de l'information : barres du
comparatif et pastilles d'équipe absentes (fonds non imprimés), colonne « Données nécessaires » de la couverture coupée
au bord droit (cellules sans retour à la ligne), menus de navigation et liens d'export imprimés, thème sombre du système
appliqué au papier. Une feuille ``@media print`` corrige ces points sans toucher l'affichage écran."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _print_css(css):
    i = css.index("@media print{")
    depth, j = 0, i + len("@media print")
    while True:
        depth += {"{": 1, "}": -1}.get(css[j], 0)
        j += 1
        if depth == 0:
            return css[i:j]


def test_report_css_has_print_rules_keeping_bars_and_wrapping_cells():
    from analytics.report import CSS
    pr = _print_css(CSS)
    assert re.search(r"nav,\.noprint\{display:none!important\}", pr)
    assert "td:not(:first-child){white-space:normal}" in pr
    assert "print-color-adjust:exact" in pr and ".bar" in pr and ".chip" in pr
    assert "--bg:#fff" in pr and "--text:#111" in pr  # thème clair forcé sur papier, même si le système est sombre
    assert "section table{display:table" in pr
    # l'écran garde son comportement (défilement horizontal sur mobile, chiffres sur une ligne)
    screen = CSS.replace(pr, "")
    assert "td:not(:first-child){white-space:nowrap}" in screen and "overflow-x:auto" in screen


def test_stats_page_navigation_is_not_printed():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p2383-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,type,issue\n1,5:00,A,3,tir,but\n2,4:00,B,7,tir,arrete\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    i = html.index("← Retour au match")
    assert 'class="noprint"' in html[html.rindex("<div", 0, i):i]
    assert "@media print{" in html


def test_app_pages_have_a_light_print_stylesheet():
    from pathlib import Path
    css = (Path(__file__).resolve().parents[1] / "static" / "simple.css").read_text(encoding="utf-8")
    pr = _print_css(css)
    for sel in (".skip-link", ".sidebar", ".topbar", ".menu", "input[type=file]"):
        assert sel in pr.split("{display:none!important}")[0]
    assert "body *{color:#111!important;background-color:transparent!important" in pr
    assert "@media print" not in css.replace(pr, "")  # une seule feuille d'impression, l'écran est inchangé
