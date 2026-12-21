"""P2-129 : bonnet « GB » / « GK » importé tel quel -> signalé comme gardienne probable, jamais convertie en 1 ou 13."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note,gardienne\n'


def _coh(csv):
    rows, _ = ev.load_events(csv)
    return ev.compute(rows)['coherence'], rows


def test_keeper_label_flagged_and_kept_as_is():
    csv = HEAD + ('1,7:00,A,GB,relance,reussie,,,,,,,\n1,6:00,A,5,tir,but,jeu_place,,,,,,\n'
                  '1,5:00,B,4,tir,arret,jeu_place,,,,,,G.K.\n')
    coh, rows = _coh(csv)
    msg = [c for c in coh if 'gardienne probable' in c]
    assert len(msg) == 1 and '« G.K., GB »' in msg[0] and 'bonnet 1 ou 13 indiscernable' in msg[0]
    assert rows[0]['joueur'] == 'GB'  # rien n'est deviné
    assert not any('à la fois par numéro' in c for c in coh)  # pas confondu avec un nom de joueuse


def test_no_keeper_message_for_numbers_only():
    coh, _ = _coh(HEAD + '1,7:00,A,1,relance,reussie,,,,,,,\n1,6:00,A,5,tir,but,jeu_place,,,,,,\n')
    assert not any('gardienne probable' in c for c in coh)
