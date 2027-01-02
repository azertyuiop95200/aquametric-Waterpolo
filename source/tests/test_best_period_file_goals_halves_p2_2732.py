"""P2-2732 (lacune 712, suite de P2-2726) : feuilles par joueuse / tableau d'équipes PAR MI-TEMPS non comparés aux buts codés dans
les points clés (« meilleure période » / « régularité ») : comparés désormais aux deux quarts codés de chaque mi-temps."""
from analytics.cli import generate_report

TEXT = ("periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n2,5:20,B,9,tir,but\n2,4:50,A,7,tir,but\n"
        "3,4:00,A,4,tir,but\n4,3:00,A,7,tir,but\n")


def _keys(meta, text=TEXT):
    html, _ = generate_report(text, team_names=("Granville", "Lille"), meta=meta)
    keys = html[html.index('<section id="cles">'):]
    return keys[:keys.index('</section>')].replace("&#x27;", "'")


def test_feuilles_de_mi_temps_differentes_du_codage():
    f = {"doc": "feuilles par joueuse de mi-temps importées", "mi_temps": True,
         "periodes": {1: {"A": 3, "B": 1}, 2: {"A": 2, "B": 0}}}
    keys = _keys({"buts_periodes_fichiers": [f]})
    assert "Granville marque autant dans chaque période (1 but)" in keys, keys
    assert ("D'après les feuilles par joueuse de mi-temps importées, Granville marque 3 buts en 1re mi-temps (P1 + P2 : 2 "
            "codés) : meilleure période et régularité ci-dessus ne valent que pour les buts codés — à vérifier.") in keys, keys
    assert "2e mi-temps" not in keys


def test_mi_temps_pas_entierement_codee_non_comparee():
    text = "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,4,tir,but\n2,5:20,B,9,tir,but\n2,4:50,A,7,tir,but\n"
    f = {"doc": "tableau d'équipes importé", "mi_temps": True, "periodes": {1: {"A": 2, "B": 1}, 2: {"A": 3, "B": 0}}}
    assert "D'après" not in _keys({"buts_periodes_fichiers": [f]}, text)


def test_feuilles_et_tableau_au_meme_compte_une_phrase_p3_2733():
    """P3-2733 (sonde 713 `sonde_deux_fichiers.py --duree 8:00 --code-lille 6:30 --feuilles mt-ecart --tableaux mt-ecart --xlsx
    fichiers`) : deux phrases mot pour mot (feuilles puis tableau d'équipes) — désormais une seule, les deux fichiers cités."""
    per = {1: {"A": 3, "B": 1}, 2: {"A": 2, "B": 0}}
    files = [{"doc": "feuilles par joueuse de mi-temps importées", "mi_temps": True, "periodes": per},
             {"doc": "tableau d'équipes importé", "mi_temps": True, "periodes": per}]
    keys = _keys({"buts_periodes_fichiers": files})
    assert keys.count("D'après") == 1, keys
    assert ("D'après les feuilles par joueuse de mi-temps importées et le tableau d'équipes importé, Granville marque 3 buts "
            "en 1re mi-temps (P1 + P2 : 2 codés)") in keys, keys
    other = [files[0], {**files[1], "periodes": {1: {"A": 2, "B": 1}, 2: {"A": 3, "B": 0}}}]
    keys = _keys({"buts_periodes_fichiers": other})
    assert keys.count("D'après") == 2 and "D'après le tableau d'équipes importé, Granville marque 3 buts en 2e mi-temps" in keys, keys
