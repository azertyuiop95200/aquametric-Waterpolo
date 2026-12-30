"""P3-2090 (sonde 649 : deux fichiers qui se recouvrent, feuille par joueuse + tableau d'équipes, AUCUN codage) : la
page Statistiques détaillait le doublon d'« actions codées dans les deux fichiers » alors qu'aucune action n'est codée.
Sans codage : seules les lectures écartées du passage revu sont dites ; avec codage : inchangé."""
from analytics.cli import generate_report

LAP = {"parts": [1, 2], "names": ["Partie1.mp4", "Partie2.mp4"], "seconds": 19.8, "junction_second": 90.0,
       "method": "reversal"}


def test_no_coding_no_coded_duplicate_wording():
    html, _errors = generate_report("periode,chrono,equipe,joueur,type,issue,video_s\n", team_names=("Granville", "Lille"),
                                    meta={"fichiers_recouvrement": [LAP]})
    assert "le fichier 2 (Partie2.mp4) reprend environ 0:20 avant la fin du fichier 1 (Partie1.mp4)" in html
    assert "aucune action codée pour ce match" in html
    assert "une action codée dans les deux fichiers" not in html


def test_coded_match_keeps_duplicate_warning():
    csv = "periode,chrono,equipe,joueur,type,issue,video_s\n1,1:45,A,4,tir,but,75\n"
    html, errors = generate_report(csv, team_names=("Granville", "Lille"), meta={"fichiers_recouvrement": [LAP]})
    assert not errors
    assert "avec les mêmes valeurs n’est comptée qu’une fois" in html
    assert "aucune action codée pour ce match" not in html
