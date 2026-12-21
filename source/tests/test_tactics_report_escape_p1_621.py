"""P1-621 : rapport_tactique.html (téléchargé, ouvert hors du site où ses scripts s'exécutent) échappe les noms saisis.

Un nom d'équipe ou de joueuse « <img onerror=…> » / « </script> » ne doit ni injecter de balise ni fermer le bloc JSON
des séquences 3D ; le JSON des séquences reste relisible avec le nom exact.
"""
import json
import re

from tests.test_tracking3d_tactics import SEGMENTS, _write_match
from tracking3d.tactics import run_on_results

HOSTILE = '</script><img src=x onerror=alert(1)>'


def test_hostile_team_name_is_escaped_in_tactical_report(tmp_path):
    _write_match(tmp_path, SEGMENTS, noise=0.4, with_ball=True)
    for f in tmp_path.glob("*.csv"):
        f.write_text(f.read_text(encoding="utf-8").replace("Clairs", HOSTILE.replace(",", " ")), encoding="utf-8")
    r = run_on_results(tmp_path)
    assert HOSTILE in r["equipes"]                       # le calcul garde le nom exact
    html = (tmp_path / "rapport_tactique.html").read_text(encoding="utf-8")
    assert "<img src=x" not in html                       # aucune balise injectée (titres, tableaux, SVG, observations)
    assert "&lt;img src=x onerror=alert(1)&gt;" in html   # le nom reste lisible, échappé
    blocks = re.findall(r'<script type="application/json" id="(seq\d+)">(.*?)</script>', html, re.S)
    assert blocks and html.count('class="v3d" data-v3d=') == len(blocks)   # aucun bloc JSON fermé par le nom
    assert any(HOSTILE in json.dumps(json.loads(b), ensure_ascii=False) for _, b in blocks)
