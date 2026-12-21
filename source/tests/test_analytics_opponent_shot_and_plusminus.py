"""P1-89 : +/- mesuré (0) pour une joueuse entrée sans but pendant son temps de jeu.
P1-90 : un tir adverse codé entre-temps prouve la perte du ballon (moment du tir)."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _S(body):
    rows, errors = ev.load_events(HEAD + body)
    assert not errors, errors
    return ev.compute(rows)


def test_player_on_court_without_goal_has_zero_plus_minus():
    S = _S('1,8:00,A,4,entree,,\n1,8:00,A,5,entree,,\n1,6:00,A,5,sortie,,\n1,6:00,A,9,entree,,\n'
           '1,5:00,B,7,tir,but,\n1,3:00,A,8,tir,arret,\n')
    assert S['joueuses'][('A', '5')]['plus_moins'] == 0      # sortie avant le but : mesuré 0, pas « – »
    assert S['joueuses'][('A', '4')]['plus_moins'] == -1
    assert S['joueuses'][('A', '9')]['plus_moins'] == -1
    assert S['joueuses'][('A', '8')]['plus_moins'] is None   # jamais entrée : temps de jeu inconnu
    assert S['joueuses'][('B', '7')]['plus_moins'] is None


def test_no_goal_in_match_gives_zero_for_entered_players():
    S = _S('1,8:00,A,4,entree,,\n1,7:00,A,4,tir,arret,\n')
    assert S['joueuses'][('A', '4')]['plus_moins'] == 0


def test_opponent_shot_in_between_unlinks_shot_timing():
    S = _S('1,8:00,A,,possession,,\n1,7:50,B,7,tir,arret,\n1,7:35,A,4,tir,arret,\n')
    m = S['equipes']['A']['moment_tir']
    assert all(b['tirs'] == 0 for b in m['tranches'].values()) and m['non_rattaches'] == 1


def test_opponent_shot_at_possession_start_keeps_shot_linked():
    """Tir adverse au même instant que le début de la possession (arrêt puis relance) : le tir reste rattaché."""
    S = _S('1,7:50,B,7,tir,arret,\n1,7:50,A,,possession,,\n1,7:45,A,4,tir,but,\n')
    m = S['equipes']['A']['moment_tir']
    assert m['tranches']['0-10 s']['tirs'] == 1 and m['non_rattaches'] == 0



def test_passes_without_passer_do_not_name_a_hub():
    """P3-6 : passes codées sans joueuse -> pas de « jeu articulé autour de la #? »."""
    from analytics.report import insights
    text = ' '.join(insights(_S('1,7:00,A,,passe,reussie,\n1,6:50,A,,passe,ratee,\n')))
    assert '1/2 passes réussies' in text and '#?' not in text and 'articulé' not in text
    text = ' '.join(insights(_S('1,7:00,A,4,passe,reussie,\n')))
    assert 'jeu articulé autour de la #4' in text


FULL = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2\n'


def _S2(body):
    rows, errors = ev.load_events(FULL + body)
    assert not errors, errors
    return ev.compute(rows)


def test_hub_requires_successful_passes_and_a_strict_leader_p1_166():
    """P1-166 : passes toutes ratées ou égalité -> pas de « jeu articulé autour de… » ni de plaque tournante."""
    from analytics.report import insights
    S = _S2('1,7:00,A,6,passe,ratee,,,,4\n1,6:50,A,4,passe,ratee,,,,6\n')
    assert S['equipes']['A']['passes']['plaque_tournante'] is None
    text = ' '.join(insights(S))
    assert '0/2 passes réussies' in text and 'articulé' not in text
    S = _S2('1,7:00,A,6,passe,reussie,,,,4\n1,6:50,A,7,passe,reussie,,,,8\n')
    assert S['equipes']['A']['passes']['plaque_tournante'] is None  # 4 joueuses à 1 implication chacune
    S = _S2('1,7:00,A,6,passe,reussie,,,,4\n1,6:50,A,4,passe,reussie,,,,8\n1,6:40,A,9,passe,ratee,,,,4\n')
    assert S['equipes']['A']['passes']['plaque_tournante'] == '4'


def test_most_profitable_zone_needs_two_zones_and_a_goal_p1_166():
    """P1-166 : une seule zone à ≥ 4 tirs (0/4) n'est pas « la plus rentable »."""
    from analytics.report import insights
    lines = ''.join(f'1,7:{50 - i:02d},A,4,tir,arret,jeu_place,3,10\n' for i in range(4))
    lines += '1,6:00,A,5,tir,but,jeu_place,6,2\n'
    text = ' '.join(insights(_S2(lines)))
    assert 'zone la plus utilisée' in text and 'la plus rentable' not in text


def test_most_profitable_zone_must_beat_other_zones_and_team_average_p1_173():
    """P1-173 : une zone à 1/4 n'est pas « la plus rentable » si elle ne dépasse pas la moyenne ; égalité = rien."""
    from analytics.report import insights

    def shots(n_goal, n_miss, x, y, start):
        out = ''
        for i in range(n_goal + n_miss):
            res = 'but' if i < n_goal else 'arret'
            out += f'1,{start - i // 60}:{59 - (i % 60):02d},A,4,tir,{res},jeu_place,{x},{y}\n'
        return out
    # zone 1 : 1/4, zone 2 : 0/4, zone 3 : 2/2 -> moyenne 3/10 = 30 % > 25 % : pas de zone « rentable »
    lines = shots(1, 3, 3, 10, 7) + shots(0, 4, 6, 2, 5) + shots(2, 0, 1, 1, 3)
    text = ' '.join(insights(_S2(lines)))
    assert 'la plus rentable' not in text
    # égalité 2/4 et 2/4 -> rien
    text = ' '.join(insights(_S2(shots(2, 2, 3, 10, 7) + shots(2, 2, 6, 2, 5))))
    assert 'la plus rentable' not in text
    # 3/4 contre 1/4 -> citée
    text = ' '.join(insights(_S2(shots(3, 1, 3, 10, 7) + shots(1, 3, 6, 2, 5))))
    assert 'la plus rentable (≥ 4 tirs)' in text and '(3/4)' in text
