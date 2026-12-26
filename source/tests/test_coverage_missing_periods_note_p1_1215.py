"""P1-1215 : codage arrêté à la mi-temps (P3, P4 sans action) : la couverture disait « Buts et score ● Mesuré » sans réserve,
alors que l'en-tête dit « Score partiel ». Statuts inchangés (mesurés sur les périodes codées), réserve écrite au-dessus."""
import re

from analytics.cli import generate_report

HALF = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,3,tir,but\n1,5:00,B,7,tir,arret\n2,7:00,A,3,tir,hors_cadre\n2,6:00,B,7,tir,but\n"


def _cov(csv):
    html, _ = generate_report(csv, team_names=("Caen", "Sète"))
    sec = html[html.index('<section id="couverture">'):]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", sec[:sec.index("</section>")])).replace("&#x27;", "'")


def test_missing_periods_said_above_coverage():
    t = _cov(HALF)
    assert ("Périodes P3, P4 sans aucune action codée : « Mesuré » et « Partiel » ne valent que pour les périodes codées "
            "(statistiques du match partielles, rien n'est complété).") in t, t
    assert "Buts et score ● Mesuré" in t  # statut inchangé : mesuré sur les périodes codées


def test_one_missing_period_singular():
    t = _cov(HALF + "3,7:00,A,3,tir,but\n")
    assert "Période P4 sans aucune action codée :" in t, t


def test_full_match_no_note():
    t = _cov(HALF + "3,7:00,A,3,tir,but\n4,7:00,B,7,tir,but\n")
    assert "sans aucune action codée" not in t
