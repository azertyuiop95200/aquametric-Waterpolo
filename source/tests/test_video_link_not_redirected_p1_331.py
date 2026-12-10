"""P1-331 : les liens « ▶ » des chronologies et rapports pointent vers ``/matches/{id}#t=<s>`` (lecteur de la page du
match). Pour tout match du parcours d'analyse, ``premium-product.js`` redirigeait cette page vers le rapport
(``location.replace(result_url)``) : l'instant était perdu, aucune vidéo ne s'ouvrait. La redirection ne s'applique plus
quand l'adresse porte un instant ``#t=`` (vérifié dans Chromium : lecteur positionné à 35 s)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_redirect_skips_video_instant_links():
    js = (ROOT / "static" / "premium-product.js").read_text(encoding="utf-8")
    line = next(l for l in js.splitlines() if "if(directMatch&&" in l)
    assert "location.hash" in line and "#t=" in line
    assert "location.replace(d.result_url)" in js  # le renvoi vers le rapport reste pour la page du match sans instant


def test_match_page_seeks_from_hash():
    app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert re.search(r"location\.hash\.match\(/\^#t=", app_js)


def test_cache_busting_version_bumped():
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert "premium-product.js?v=12.2.0.5" in base
