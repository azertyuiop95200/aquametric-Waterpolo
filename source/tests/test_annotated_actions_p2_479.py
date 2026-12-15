"""P2-479 : section « Actions annotées » du rapport statistique — notes codées (raison d'une perte, « vu en vidéo »)
reprises telles quelles dans l'ordre du jeu ; absente (ni section ni lien de navigation) quand aucune note n'est codée."""
import html as H

from analytics.app_bridge import merge_csv_files
from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _section(html):
    return html.split('<section id="annotees">', 1)[1].split('</section>', 1)[0]


def test_notes_listed_in_game_order_with_video_link():
    csv = (HEAD + '2,5:00,A,4,perte,,,,,,300,raison : mauvaise passe\n'
           '1,6:00,B,7,tir,arret,,,,,100,vu en vidéo <relire>\n1,5:00,A,5,tir,but,,,,,,\n')
    html, _ = generate_report(csv, team_names=('Nice', 'Lille'), meta={'video_link': '/matches/4#t='})
    sec = _section(html)
    text = H.unescape(sec)
    assert text.index('vu en vidéo <relire>') < text.index('raison : mauvaise passe')
    assert '&lt;relire&gt;' in sec  # échappé
    assert 'Perte de balle' in text and 'Tir · Arrêt' in text and 'Lille' in text
    assert 'href="/matches/4#t=300"' in sec
    assert 'href="#annotees"' in html and html.index('href="#annotees"') < html.index('href="#qualite"')
    assert text.count('<tr>') == 3  # en-tête + 2 actions annotées (le but sans note n'y est pas)


def test_no_note_no_section():
    html, _ = generate_report(HEAD + '1,5:00,A,5,tir,but,,,,,,\n')
    assert 'id="annotees"' not in html and '#annotees' not in html


def test_reason_from_import_appears_in_report():
    text, _, errors, _ = merge_csv_files(
        [("m.csv", "periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,perte,Ballon perdu (marcher)\n")], conflicts=[])
    assert not errors
    html, _ = generate_report(text)
    assert 'raison : Ballon perdu (marcher)' in H.unescape(_section(html))
