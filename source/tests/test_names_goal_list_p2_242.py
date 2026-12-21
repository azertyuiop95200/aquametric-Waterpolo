"""P2-242 : noms importés absents de la liste des buts (buteuse, passeuse), de l'infobulle du score, du tableau des
exclusions (fautive / provoquée par), du réseau de passes et des tirs au but : seul « #7 » s'affichait alors que le
tableau des joueuses montrait « #7 Anna Martin »."""
import os

from analytics.app_bridge import merge_csv_files

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

CSV = ("Période;Chrono;Équipe;N°;Nom;Action;Résultat;Passeuse;Receveuse\n"
       "1;07:30;A;7;Anna Martin;Tir;But;4;\n1;07:10;A;4;Inès Blanc;Passe;Réussie;;7\n"
       "1;07:00;B;5;Jade Durand;Exclusion;;;\n1;06:00;B;3;Zoé Roux;Tir;But;;\n")


def _report():
    from analytics.cli import generate_report
    merged, _, errors, _ = merge_csv_files([("club.csv", CSV.encode())])
    assert not errors, errors
    return generate_report(merged, title="t")[0]


def test_names_in_goal_list_score_tooltip_exclusions_and_passes():
    html = _report()
    goals = html[html.index('id="listeButs"'):]
    goals = goals[:goals.index("</table>")]
    assert "Anna Martin" in goals and "Inès Blanc" in goals and "Zoé Roux" in goals
    assert "#7 Anna Martin →" in html  # infobulle de l'évolution du score (texte brut)
    excl = html[html.index('id="listeExclusions"'):]
    assert "Jade Durand" in excl[:excl.index("</table>")]
    assert "#4" in html and "Inès Blanc</span> → #7" in html  # liaison du réseau de passes


def test_no_name_column_keeps_cap_only():
    from analytics.cli import generate_report
    merged, _, errors, _ = merge_csv_files([("x.csv", b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,7,tir,but\n")])
    html = generate_report(merged, title="t")[0]
    goals = html[html.index('id="listeButs"'):]
    assert "player-name" not in goals[:goals.index("</table>")]
