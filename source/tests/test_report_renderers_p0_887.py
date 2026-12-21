"""P0-887 : deux rendus du rapport après la fusion de ``match-complet`` : match codé / importé et match lu sur vidéo."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,situation,x,y\n"
       "1,7:00,A,7,tir,but,jeu_place,3,10\n1,6:00,B,4,exclusion,,,,\n1,5:50,A,8,tir,but,superiorite,,\n")


def test_coded_match_keeps_its_report():
    html, errors = generate_report(CSV, team_names=("Rouen", "Nice"))
    assert not errors
    assert "2 – 0" in html and 'class="hero"' not in html
    assert "1/1 buts localisés marqués à moins de 5 m (1 but non localisé)" in html


def test_video_match_report_shows_measured_reliability():
    html, errors = generate_report(CSV, team_names=("Rouen", "Nice"), fiabilite={
        "Buts et score": {"source": "Feuille officielle", "justesse": "vérifié sur la feuille"}})
    assert not errors
    assert 'class="hero"' in html and "2 – 0" in html
    assert "vérifié sur la feuille" in html and "non évaluée" in html      # justesse jamais supposée
    assert "1 des 1 buts placés sur la carte sont marqués à moins de 5 m (1 but sans position)" in html


def test_renderer_can_be_chosen_without_reliability():
    html, _ = generate_report(CSV, rendu="video")
    assert 'class="hero"' in html


def test_video_report_names_uncoded_types_instead_of_zero():
    """Contrôles de ``match-complet`` (R105) sur le rendu vidéo : ligne non codée retirée et nommée, jamais 0."""
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,\n'
                              '1,6:00,B,4,tir,arret,\n', rendu="video")
    assert '<tr><td>Contres</td>' not in html and 'Non mesurés dans ce match' in html and 'Contres' in html
    assert '<tr><td>Arrêts (tirs cadrés adverses)</td><td>1</td><td>0</td></tr>' in html
    html, _ = generate_report('periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,tir,but,\n'
                              '1,6:00,A,5,interception,,\n', rendu="video")
    row = html[html.find('id="joueuses"'):]
    row = row[row.find('#5</b>'):]
    row = row[:row.find('</tr>')]
    assert '<td data-v="1" class="z">1</td>' in row and row.count('data-v="-999"') >= 4
