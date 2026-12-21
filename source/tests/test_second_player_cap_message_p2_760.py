"""P2-760 : bonnet hors 1–14 dans la colonne de la 2e joueuse : rôle et équipe nommés (avant : « (joueur2) »)."""
from analytics.consistency import checks
from analytics.events import load_events


def _issues(rows):
    text = 'periode,chrono,equipe,joueur,type,issue,joueur2\n' + '\n'.join(rows) + '\n'
    events, errors = load_events(text)
    assert not errors
    return [i for i in checks(events, names={'A': 'Nice', 'B': 'Lille'}) if i.startswith('Bonnet #')]


def test_assist_receiver_and_drawn_foul_name_role_and_team():
    issues = _issues(['1,7:00,A,5,tir,but,0', '1,6:00,B,4,passe,reussie,22', '1,5:00,A,3,exclusion,,31'])
    assert 'Bonnet #0 (passeuse décisive, Nice) utilisé 1 fois : les bonnets vont de 1 à 14.' in issues
    assert 'Bonnet #22 (receveuse, Lille) utilisé 1 fois : les bonnets vont de 1 à 14.' in issues
    assert 'Bonnet #31 (exclusion provoquée par, Lille) utilisé 1 fois : les bonnets vont de 1 à 14.' in issues
    assert not any('joueur2' in i for i in issues)


def test_player_message_is_unchanged():
    assert _issues(['1,7:00,A,15,tir,but,']) == ['Bonnet #15 (Nice) utilisé 1 fois : les bonnets vont de 1 à 14.']
