"""P2-2726 (sonde 712 `sonde_deux_fichiers.py --duree 8:00 --code-lille 6:30 --feuilles ecart --tableaux juste --xlsx fichiers`) :
« Granville marque autant dans chaque période (1 but) » alors que les feuilles par joueuse de période importées lui donnent 2 buts
en P1 : limite dite dans les points clés, rien n'est corrigé."""
from analytics.cli import generate_report

TEXT = ("periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n2,5:20,B,9,tir,but\n2,4:50,A,7,tir,but\n")
SHEETS = {"doc": "feuilles par joueuse de période importées",
          "periodes": {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}


def _keys(meta):
    html, _ = generate_report(TEXT, team_names=("Granville", "Lille"), meta=meta)
    keys = html[html.index('<section id="cles">'):]
    return keys[:keys.index('</section>')]


def test_feuille_de_periode_differente_du_codage():
    keys = _keys({"buts_periodes_fichiers": [SHEETS]})
    assert "Granville marque autant dans chaque période (1 but)" in keys
    assert ("D'après les feuilles par joueuse de période importées, Granville marque 2 buts en P1 (1 codé) : meilleure "
            "période et régularité ci-dessus ne valent que pour les buts codés — à vérifier.") in keys.replace("&#x27;", "'"), keys
    team = {"doc": "tableau d'équipes importé", "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}}}
    keys = _keys({"buts_periodes_fichiers": [team]}).replace("&#x27;", "'")
    assert "D'après le tableau d'équipes importé, Granville marque 0 but en P2 (1 codé)" in keys, keys


def test_rien_si_les_fichiers_comptent_comme_le_codage():
    same = {"doc": "tableau d'équipes importé", "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}}
    assert "D'après" not in _keys({"buts_periodes_fichiers": [same]})
    assert "D'après" not in _keys(None)
