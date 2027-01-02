"""P3-2761 (sonde 716, rapport coach d'un lien YouTube sans événement vérifié) : « Quel crédit accorder à ce rapport ? » montrait
une jauge remplie au tiers (35 %) avec « 0 événement vérifié » et « Données insuffisantes » : un crédit affiché sans aucune donnée
vérifiée. Jauge vide à 0 événement vérifié ; 35 % dès 1 événement, 65 % dès 12, 90 % dès 30 (inchangé)."""
import re

from tests.test_silent_team_notice_p2_2443 import _match
from tests.test_team_matches_record_p2_266 import WIN


def test_jauge_vide_sans_evenement_verifie():
    client, mid = _match(WIN)
    html = client.get(f"/matches/{mid}/report").text
    width = int(re.search(r'class="quality-meter"><div style="width:(\d+)%"', html).group(1))
    verified = int(re.search(r'<p><b>(\d+)</b><span>événements? vérifiés?</span>', html).group(1))
    assert verified == 0, verified  # fichier de stats importé : rien de vérifié sur la vidéo
    assert width == 0, html[html.find("quality-meter") - 50:][:200]


def test_paliers_inchanges():
    from jinja2 import Environment
    src = open("templates/report.html", encoding="utf-8").read()
    expr = re.search(r'width:(\{% if report\.data_quality\.verified_events.*?\{% endif %\})%', src).group(1)
    tpl = Environment().from_string(expr)
    got = {n: tpl.render(report={"data_quality": {"verified_events": n}}) for n in (0, 1, 11, 12, 29, 30)}
    assert got == {0: "0", 1: "35", 11: "35", 12: "65", 29: "65", 30: "90"}, got
