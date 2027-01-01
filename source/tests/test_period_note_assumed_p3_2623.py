"""P3-2623 (sonde 702) : « Définitions … Périodes de 8 min. » sans réserve alors que la durée n'est pas réglée pour le match
(ou que le réglage 8:00 par défaut n'est confirmé par aucun chrono lu) — ailleurs la page dit « durée … non confirmée »."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,situation\n"
       "1,6:40,A,5,tir,but,jeu_place\n"
       "2,3:00,B,9,tir,arret,jeu_place\n")


def _defs(html):
    return html.split('Définitions', 1)[1]


def test_assumed_length_said():
    html, _ = generate_report(CSV, meta={"duree_periode_reglee": False})
    assert "Périodes de 8 min (durée supposée : non réglée pour ce match, ou réglage par défaut non confirmé" in _defs(html)


def test_set_length_or_no_information_unchanged():
    html, _ = generate_report(CSV, period_s=420, meta={"duree_periode_reglee": True})
    assert "Périodes de 7 min." in _defs(html) and "durée supposée" not in _defs(html)
    html, _ = generate_report(CSV)
    assert "Périodes de 8 min." in _defs(html)
