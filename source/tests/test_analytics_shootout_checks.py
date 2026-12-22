"""P1-55 : contrôles de cohérence de la séance de tirs au but (signalés, jamais corrigés)."""
from analytics import events as ev
from analytics.app_bridge import coding_summary

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'


def _csv(match_goals, shootout):
    rows = [f'1,{7 - i % 7}:00,{t},{i % 5 + 2},tir,but,jeu_place,,,,,' for i, t in enumerate(match_goals)]
    rows += [f'5,0:00,{t},{i + 2},tir,{issue},tirs_au_but,,,,,' for i, (t, issue) in enumerate(shootout)]
    return HEAD + '\n'.join(rows) + '\n'


def _coherence(csv):
    rows, errors = ev.load_events(csv)
    assert not errors, errors
    return ev.compute(rows)['coherence']


def test_valid_shootout_raises_nothing():
    # P2-1062 : séance complète selon le règlement (5 tirs chacune, 3–2) ; l'ancienne (2–1 après 2 tirs chacune) n'était
    # pas terminée (WA annexe 3 art. 1.4) et est maintenant signalée.
    csv = _csv('ABAB', [('A', 'but'), ('B', 'arret'), ('A', 'but'), ('B', 'but'), ('A', 'arret'), ('B', 'but'),
                        ('A', 'but'), ('B', 'arret'), ('A', 'arret'), ('B', 'arret')])
    assert not [c for c in _coherence(csv) if 'tirs au but' in c.lower()]


def test_shootout_without_tied_score_flagged():
    csv = _csv('AAB', [('A', 'but'), ('B', 'arret')])
    msgs = [c for c in _coherence(csv) if 'Séance de tirs au but codée' in c]
    assert msgs and '2–1' in msgs[0]


def test_shootout_shot_count_gap_flagged():
    csv = _csv('AB', [('A', 'but'), ('A', 'but'), ('A', 'arret'), ('B', 'arret')])
    assert any('alternance' in c for c in _coherence(csv))


def test_tied_shootout_flagged_and_in_summary():
    csv = _csv('AB', [('A', 'but'), ('B', 'but')])
    assert any('à égalité (1–1)' in c for c in _coherence(csv))
    assert any('à égalité (1–1)' in c for c in coding_summary(csv)['coherence'])


def test_no_shootout_no_message():
    assert not [c for c in _coherence(_csv('AAB', [])) if 'tirs au but' in c.lower()]


def test_shootout_detail_in_summary_and_report():
    from analytics.cli import generate_report
    csv = _csv('AB', [('A', 'but'), ('B', 'arret'), ('A', 'hors_cadre'), ('B', 'arret')])
    rows, _ = ev.load_events(csv)
    det = ev.compute(rows)['tirs_au_but']['detail']
    assert [(d['equipe'], d['joueur'], d['issue']) for d in det] == [
        ('A', '2', 'but'), ('B', '3', 'arret'), ('A', '4', 'hors_cadre'), ('B', '5', 'arret')]
    html, errors = generate_report(csv, team_names=('Nice', 'Lille'))
    assert not errors
    assert 'id="tirsAuButDetail"' in html and 'Nice : ✓#2 ✗#4' in html and 'Lille : ✗#3 ✗#5' in html
