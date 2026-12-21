"""P2-293 / P3-89 : résumé du codage mis en cache par contenu ; contrôle « supériorité sans exclusion » en O(n²).

Avant, « Vos matchs » et le tableau de bord recalculaient le résumé complet de chaque match codé à chaque affichage
(~0,4 s par match de 3 000 lignes) et ``consistency._excl_covers`` rebalayait tout le codage pour chaque couple
exclusion × possession.
"""
import random

from analytics import app_bridge, consistency
from analytics.pool import Pool

CSV = ('periode,chrono,equipe,joueur,type,issue,situation\n'
       '1,7:40,A,4,possession,but,jeu_place\n'
       '1,7:20,A,4,tir,but,jeu_place\n'
       '1,7:00,B,9,possession,tir_rate,jeu_place\n'
       '1,6:50,B,9,tir,arret,jeu_place\n')


def test_summary_is_cached_by_content_and_settings(monkeypatch):
    calls = []
    real = app_bridge._coding_summary
    monkeypatch.setattr(app_bridge, '_coding_summary', lambda *a: calls.append(a) or real(*a))
    monkeypatch.setattr(app_bridge, '_SUMMARY_CACHE', type(app_bridge._SUMMARY_CACHE)())
    first = app_bridge.coding_summary(CSV, names={'A': 'Granville', 'B': 'Rouen'})
    first['names'] = 'modifié par l\'appelant'          # les appelants complètent le dictionnaire
    first['timeline'].clear()
    again = app_bridge.coding_summary(CSV, names={'A': 'Granville', 'B': 'Rouen'})
    assert len(calls) == 1 and 'names' not in again and again['timeline'] and again['score'] == {'A': 1, 'B': 0}
    # Toute modification du texte ou d'un réglage recalcule (jamais de résumé périmé).
    changed = app_bridge.coding_summary(CSV + '1,6:30,B,9,tir,but,jeu_place\n', names={'A': 'Granville', 'B': 'Rouen'})
    assert changed['score'] == {'A': 1, 'B': 1}
    app_bridge.coding_summary(CSV, names={'A': 'Granville', 'B': 'Lille'})
    app_bridge.coding_summary(CSV, names={'A': 'Granville', 'B': 'Rouen'}, period_s=420)
    app_bridge.coding_summary(CSV, names={'A': 'Granville', 'B': 'Rouen'}, pool=Pool.for_category('hommes'))
    app_bridge.coding_summary(CSV, names={'A': 'Granville', 'B': 'Rouen'}, readings=[{'second': 3, 'score': '1-0'}])
    assert len(calls) == 6


def test_summary_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(app_bridge, '_SUMMARY_CACHE', type(app_bridge._SUMMARY_CACHE)())
    for i in range(app_bridge._SUMMARY_CACHE_SIZE + 5):
        app_bridge.coding_summary(CSV + f'1,{i % 6}:0{i % 10},A,{i % 13 + 1},passe,reussie,\n')
    assert len(app_bridge._SUMMARY_CACHE) == app_bridge._SUMMARY_CACHE_SIZE


def _old_excl_covers(x, poss, events):
    """Formule d'avant P3-89 (référence)."""
    if consistency._is_brutality(x) and consistency._excl_window(x, poss):
        return True
    if x['periode'] != poss['periode']:
        return False
    nxt = [o['t'] for o in events if o['type'] == 'possession' and o is not poss and o['periode'] == poss['periode']
           and o['t'] > poss['t']]
    end = min(nxt) if nxt else poss['t'] + 35
    return poss['t'] - consistency.EXCLUSION_S - 2 <= x['t'] <= max(poss['t'] + 2, end)


def test_exclusion_cover_matches_the_previous_formula():
    rng = random.Random(7)
    for _ in range(200):
        events = []
        for _ in range(rng.randint(1, 25)):
            p = rng.randint(1, 3)
            t = (p - 1) * 480 + rng.randint(0, 480)
            typ = rng.choice(['possession', 'possession', 'exclusion', 'tir'])
            events.append({'type': typ, 'periode': p, 't': t, 'equipe': rng.choice('AB'),
                           'note': 'brutalité' if typ == 'exclusion' and rng.random() < .2 else ''})
        excl = [e for e in events if e['type'] == 'exclusion']
        for poss in (e for e in events if e['type'] == 'possession'):
            assert consistency._covered(poss, excl, events) == any(_old_excl_covers(x, poss, events) for x in excl)


def test_possession_end_computed_once_per_possession(monkeypatch):
    calls = []
    real = consistency._poss_end
    monkeypatch.setattr(consistency, '_poss_end', lambda poss, events: calls.append(1) or real(poss, events))
    lines = ['periode,chrono,equipe,joueur,type,issue,situation']
    for i in range(40):
        s = 470 - i * 11
        lines.append(f'1,{s // 60}:{s % 60:02d},B,{i % 13 + 1},exclusion,,')
        lines.append(f'1,{s // 60}:{s % 60:02d},A,,possession,tir_rate,superiorite')
    rows, errors = app_bridge.load_events('\n'.join(lines) + '\n')
    assert not errors
    issues = consistency.checks(rows, names={'A': 'A', 'B': 'B'})
    assert not any('possession' in i and 'supériorité' in i and 'sans exclusion' in i for i in issues)
    assert len(calls) <= 40   # une fois par possession « supériorité » (avant : 40 × 40 balayages complets)


def test_shot_timing_unchanged_on_random_codings():
    """P3-90 : tirs adverses filtrés une fois dans ``shot_timing`` — mêmes tranches que le calcul d'origine."""
    from analytics import advanced

    rng = random.Random(11)
    for _ in range(150):
        lines = ['periode,chrono,equipe,joueur,type,issue,situation']
        for _ in range(rng.randint(2, 30)):
            s = rng.randint(0, 480)
            typ = rng.choice(['possession', 'tir', 'tir'])
            issue = rng.choice(['but', 'tir_rate', 'perte']) if typ == 'possession' else rng.choice(['but', 'arret'])
            lines.append(f'{rng.randint(1, 2)},{s // 60}:{s % 60:02d},{rng.choice("AB")},{rng.randint(1, 13)},{typ},'
                         f'{issue},{rng.choice(["jeu_place", "penalty", "contre_attaque"])}')
        rows, _ = app_bridge.load_events('\n'.join(lines) + '\n')
        for team in 'AB':
            got = advanced.shot_timing(rows, team)
            # Référence : même calcul, tir adverse cherché dans TOUS les événements (formule d'avant P3-90).
            if got is None:
                continue
            unlinked = 0
            for e in rows:
                if e['type'] != 'tir' or e['equipe'] != team or e['situation'] == 'penalty':
                    continue
                last = None
                for p in (x for x in rows if x['type'] == 'possession' and x['periode'] == e['periode']):
                    if p['t'] < e['t'] or (p['t'] == e['t'] and p['equipe'] == team):
                        if last is None or p['t'] > last['t'] or (p['t'] == last['t'] and p['equipe'] == team):
                            last = p
                start = last['t'] if last is not None and last['equipe'] == team else None
                if start is not None and any(o['type'] == 'tir' and o['equipe'] != team and o['periode'] == e['periode']
                                             and start < o['t'] < e['t'] for o in rows):
                    start = None
                if start is None or not 0 <= e['t'] - start < 35.01:
                    unlinked += 1
            assert got['non_rattaches'] == unlinked
