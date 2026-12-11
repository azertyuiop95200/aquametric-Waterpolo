"""P2-285 (passage 181) : « Choix de tir, alternatives, 3D ◐ Partiel » (tirs localisés sans suivi vidéo) ne disait pas ce
qui manque, contrairement aux autres familles partielles (P2-279)."""
from analytics import advanced
from analytics import events as ev


def test_localized_shots_without_tracking_name_missing_tracking():
    rows, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue,x,y\n1,07:00,A,4,tir,but,3,10\n'
                             '1,06:00,B,7,tir,arret,4,8\n')
    row = next(r for r in advanced.coverage(rows) if r['famille'].startswith('Choix de tir'))
    assert row['statut'] == 'Partiel'
    assert row['prerequis'].startswith('Tirs localisés + suivi vidéo synchronisé — manque : suivi vidéo calibré')


def test_no_localized_shot_stays_unmeasured_without_missing_note():
    rows, _ = ev.load_events('periode,chrono,equipe,joueur,type,issue\n1,07:00,A,4,tir,but\n1,06:00,B,7,tir,arret\n')
    row = next(r for r in advanced.coverage(rows) if r['famille'].startswith('Choix de tir'))
    assert row['statut'] == 'Non mesuré' and 'manque' not in row['prerequis']
