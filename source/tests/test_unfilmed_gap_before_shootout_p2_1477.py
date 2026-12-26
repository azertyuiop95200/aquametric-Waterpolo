"""P2-1477 : fin de Q4 non filmée, la vidéo reprend sur la séance de tirs au but. Le score du bandeau après le morceau
compte déjà des tirs au but réussis : il ne doit pas faire croire à un but du match marqué pendant le morceau."""
from analytics.cli import filmed_gaps
from services.autonomous_engine import unfilmed_gaps


def _obs(label='PSO', scores=((11, 10), (11, 11), (12, 11), (12, 12), (13, 12))):
    obs = []
    for i, c in enumerate(range(180, 59, -10)):  # Q4 3:00 → 1:00 à 10-10, filmé
        obs.append(dict(second=1000 + i * 10, period=4, clock_seconds=c, home_score=10, away_score=10,
                        raw_text=f"Q4 {c // 60}:{c % 60:02d} 10 10"))
    t = obs[-1]['second'] + 20  # coupure : la vidéo reprend 20 s plus tard sur la séance
    for h, a in scores:
        for _ in range(4):
            obs.append(dict(second=t, period=4, clock_seconds=0, home_score=h, away_score=a,
                            raw_text=f"{label} 0:00 {h} {a}".strip()))
            t += 8
    return obs


ROWS = [{'periode': p} for p in (1, 2, 3, 4)]


def test_seance_affichee_score_apres_omis():
    gaps = unfilmed_gaps(_obs())
    assert len(gaps) == 1
    g = gaps[0]
    assert g['score_before'] == [10, 10] and 'score_after' not in g and g['after_shootout'] is True
    assert g['clock_before'] == 60 and g['clock_after'] == 0
    assert filmed_gaps(gaps, ROWS, 480) == []  # aucun but du match déduit du morceau


def test_seance_chrono_fige_sans_libelle():
    gaps = unfilmed_gaps(_obs(label='Q4'))
    assert len(gaps) == 1 and 'score_after' not in gaps[0] and gaps[0]['after_shootout'] is True
    assert filmed_gaps(gaps, ROWS, 480) == []


def test_but_a_la_sirene_garde_le_score():
    gaps = unfilmed_gaps(_obs(label='Q4', scores=((11, 10),)))
    assert len(gaps) == 1 and gaps[0]['score_after'] == [11, 10] and 'after_shootout' not in gaps[0]
    holes = filmed_gaps(gaps, ROWS, 480)
    assert len(holes) == 1 and holes[0]['buts'] == 1
