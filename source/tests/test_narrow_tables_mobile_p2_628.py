"""P2-628 : ``premium-product.js`` enveloppe chaque tableau dans ``.aq-table-wrap`` et lui donne ``.aq-table``
(largeur minimale 720 px). Pour un petit tableau (ex. « Codage | équipe A | équipe B » des pages tactique / rapport),
à 360 px toutes les valeurs étaient hors écran : seul le libellé restait visible (vérifié dans Chromium)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_small_tables_lose_the_720px_minimum():
    js = (ROOT / "static" / "premium-product.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "premium-product.css").read_text(encoding="utf-8")
    assert "r.cells.length))<=4) table.classList.add('aq-table-narrow')" in js
    assert ".aq-table.aq-table-narrow{min-width:0}" in css
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert "premium-product.css?v=12.2.0&r=20261218" in base and "premium-product.js?v=12.2.0.5&r=20261219" in base


def test_server_rendered_national_ranking_is_narrow():
    html = (ROOT / "templates" / "premium_national_teams.html").read_text(encoding="utf-8")
    assert '<table class="aq-table aq-table-narrow">' in html   # 4 colonnes : rang, nation, points, accès
