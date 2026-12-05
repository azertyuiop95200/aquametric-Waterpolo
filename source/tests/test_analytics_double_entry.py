"""P1-138 : entrée d'une joueuse déjà en jeu (titulaires recodés à chaque période) : temps de jeu continu depuis la
1re entrée, cohérent avec le +/- qui compte les buts de tout l'intervalle."""
from analytics import events as ev

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def test_double_entry_keeps_time_from_first_entry():
    rows, errors = ev.load_events(HEAD + '1,8:00,A,4,entree,,\n1,4:00,B,7,tir,but,\n'
                                  '2,8:00,A,4,entree,,\n2,6:00,A,4,sortie,,\n')
    assert not errors, errors
    minutes, pm, seen = ev.playing_time(rows)
    assert seen
    assert minutes[('A', '4')] == 8 * 60 + 2 * 60   # P1 entière + 2 min de P2, pas seulement 2 min
    assert pm[('A', '4')] == -1                     # le but de P1 compte : même intervalle que le temps de jeu


def test_double_entry_still_reported():
    from analytics.consistency import checks
    rows, _ = ev.load_events(HEAD + '1,8:00,A,4,entree,,\n2,8:00,A,4,entree,,\n')
    msgs = checks(rows, names={'A': 'Nice', 'B': 'Adv'})
    assert any("entrée(s) d'une joueuse déjà en jeu" in m and 'depuis la 1re entrée' in m for m in msgs)
