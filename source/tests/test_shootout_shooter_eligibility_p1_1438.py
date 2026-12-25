"""P1-1438 : séance de tirs au but — tireuse exclue pour le reste du match, ou même bonnet codé deux fois dans les 5
premiers tirs de son équipe : rien ne le signalait. Signalé seulement, rien n'est retiré."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events

NAMES = {'A': 'Nice', 'B': 'Lille'}
HEAD = "periode,chrono,equipe,joueur,type,issue,situation,gardienne,joueur2,note\n"
BASE = "".join(f"{p},7:50,A,3,tir,arret,jeu_place,1,,\n{p},7:00,B,4,tir,hors_cadre,jeu_place,,,\n" for p in (1, 2, 3, 4))
# Séance acquise 3–1 après 4 tirs chacune (tireuses différentes par défaut).
SHOOT = ("TAB,0:00,A,{a1},tir,but,tirs_au_but,,,\nTAB,0:00,B,5,tir,but,tirs_au_but,,,\n"
         "TAB,0:00,A,6,tir,but,tirs_au_but,,,\nTAB,0:00,B,6,tir,arret,tirs_au_but,,,\n"
         "TAB,0:00,A,7,tir,arret,tirs_au_but,,,\nTAB,0:00,B,7,tir,arret,tirs_au_but,,,\n"
         "TAB,0:00,A,{a4},tir,but,tirs_au_but,,,\nTAB,0:00,B,8,tir,arret,tirs_au_but,,,\n")


def _coherence(body, a1='5', a4='8'):
    text, _, errors, _ = merge_csv_files([("m.csv", (HEAD + BASE + body + SHOOT.format(a1=a1, a4=a4)).encode())])
    assert not errors, errors
    events, errors = load_events(text)
    assert not errors, errors
    return compute(events, team_names=NAMES)['coherence']


def test_excluded_player_shooting_in_shootout_flagged():
    fouls = "1,6:00,A,5,exclusion,,,,,\n2,5:00,A,5,exclusion,,,,,\n3,4:00,A,5,penalty_concede,,,,,\n"
    msgs = [m for m in _coherence(fouls) if 'exclue pour le reste du match' in m]
    assert msgs == ["Séance de tirs au but : 1 tir codé pour une joueuse exclue pour le reste du match (1er : Nice #5, exclue à P3 04:00) "
                    "— une joueuse exclue pour le reste du match ne participe pas à la séance : bonnet de la tireuse ou fautes à vérifier."], msgs
    # Exclusion définitive notée (brutalité) : même règle.
    msgs = [m for m in _coherence("2,3:00,A,5,exclusion,,,,,brutalité\n") if 'exclue pour le reste du match' in m]
    assert len(msgs) == 1 and 'exclue à P2 03:00' in msgs[0], msgs


def test_two_personal_fouls_not_flagged():
    fouls = "1,6:00,A,5,exclusion,,,,,\n2,5:00,A,5,exclusion,,,,,\n"
    assert not [m for m in _coherence(fouls) if 'exclue pour le reste du match' in m]
    assert not [m for m in _coherence("") if 'Séance de tirs au but' in m]


def test_same_cap_twice_in_first_five_shots_flagged():
    msgs = [m for m in _coherence("", a1='5', a4='5') if 'premiers tirs' in m]
    assert msgs == ["Séance de tirs au but : Nice #5 codée sur 2 des 5 premiers tirs de son équipe — les 5 premiers tirs sont tirés par "
                    "5 joueuses différentes (World Aquatics annexe 3 art. 1.4.1) : bonnet d'une tireuse à vérifier."], msgs
