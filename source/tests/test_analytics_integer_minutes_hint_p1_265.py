"""Chronos tous entiers ≤ 8 (« 7 », « 5 ») : probablement des minutes, signalés « à vérifier », jamais convertis (P1-265)."""
from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue\n"


def _merge(body, **kw):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.csv", HEAD + body)], conflicts=conflicts, **kw)
    return parsed, errors, conflicts


def test_whole_minutes_flagged_but_kept_as_seconds():
    parsed, errors, conflicts = _merge("1,7,A,5,tir,but\n1,5,B,3,tir,arret\n2,2,A,4,tir,but\n")
    assert not errors
    assert sorted(e['chrono'] for e in parsed) == [2.0, 5.0, 7.0]  # jamais converti d'office
    assert len([c for c in conflicts if 'SECONDES' in c and 'm:ss' in c]) == 1, conflicts


def test_real_clock_or_mixed_values_not_flagged():
    for body in ("1,7:00,A,5,tir,but\n1,5:30,B,3,tir,arret\n2,2:10,A,4,tir,but\n",
                 "1,7,A,5,tir,but\n1,45,B,3,tir,arret\n2,300,A,4,tir,but\n",
                 "1,7,A,5,tir,but\n1,5,B,3,tir,arret\n"):
        _, _, conflicts = _merge(body)
        assert not [c for c in conflicts if 'SECONDES' in c], (body, conflicts)


def test_limit_follows_period_length():
    _, _, conflicts = _merge("1,9,A,5,tir,but\n1,3,B,3,tir,arret\n2,10,A,4,tir,but\n", period_s=600)
    assert [c for c in conflicts if 'entre 0 et 10' in c], conflicts
