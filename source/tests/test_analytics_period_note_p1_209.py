"""La méthode du rapport annonçait toujours « Périodes de 8 min », même pour un match de jeunes (4 x 7)
ou avec une prolongation de 3 min ; et les contrôles de cohérence citaient des numéros internes (« P1-72 »)."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,situation\n"
       "1,6:40,A,5,tir,but,jeu_place\n"
       "1,4:00,B,7,tir,but,penalty\n"
       "2,3:00,A,9,tir,arret,jeu_place\n")


def test_youth_period_length_is_reported():
    html, errors = generate_report(CSV, period_s=420)
    assert errors == []
    assert 'Périodes de 7 min.' in html
    assert 'Périodes de 8 min' not in html


def test_default_period_and_overtime_length():
    html, _ = generate_report(CSV + "5,2:00,A,5,tir,but,jeu_place\n", overtime_s=180)
    assert 'Périodes de 8 min ; prolongations de 3 min.' in html


def test_half_minute_period_and_no_overtime_mention():
    html, _ = generate_report(CSV, period_s=450)
    assert 'Périodes de 7 min 30 s.' in html
    assert 'prolongations' not in html.split('Définitions', 1)[1]


def test_consistency_messages_have_no_internal_ticket_numbers():
    html, _ = generate_report(CSV)
    assert 'comptés d&#x27;après les tirs' in html or "comptés d'après les tirs" in html
    assert '(P1-72)' not in html and 'P1-87' not in html
