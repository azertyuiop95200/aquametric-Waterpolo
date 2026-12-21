"""P2-209 (décision) : fin des 30 s comptée à part, jamais ajoutée aux pertes de balle, mais affichée."""
import re

from analytics.events import compute, load_events
from analytics.report import build, insights

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
CSV = HEAD + ("1,7:30,A,5,possession,fin_30s,\n1,7:00,B,4,possession,perte,\n1,6:50,B,4,perte,,\n"
              "1,6:00,A,5,possession,perte,\n1,5:40,A,5,tir,but,\n1,5:00,B,6,possession,but,\n1,4:50,B,6,tir,but,\n"
              "1,4:00,A,7,possession,fin_30s,\n")


def _cmp(html):
    i = html.index('id="comparatif"')
    return html[i:html.index('</section>', i)]


def _row(cmp, label):
    """Valeurs (A, B) de la ligne du comparatif portant ce libellé."""
    div = next(d for d in cmp.split('<div class="cmp">') if f'>{label}</div>' in d)
    return re.findall(r'<span>([^<]*)</span>', div)


def test_shot_clock_not_counted_as_loss_but_shown():
    rows, _ = load_events(CSV)
    S = compute(rows)
    A, B = S['equipes']['A'], S['equipes']['B']
    assert A['fins_30s'] == 2 and B['fins_30s'] == 0
    assert A['pertes'] == 1 and B['pertes'] == 1  # 30 s jamais ajoutées aux pertes
    cmp = _cmp(build(S, events=rows))
    assert _row(cmp, 'Fins des 30 s (hors pertes)') == ['2', '0']
    assert _row(cmp, 'Pertes de balle') == ['1', '1']
    assert cmp.index('Pertes de balle') < cmp.index('Fins des 30 s')


def test_insight_mentions_shot_clock_apart():
    rows, _ = load_events(CSV)
    S = compute(rows)
    text = ' '.join(insights(S))
    assert 'hors 2 fins des 30 s comptées à part' in text


def test_no_shot_clock_no_row():
    rows, _ = load_events(HEAD + "1,7:00,A,4,possession,perte,\n1,6:00,B,6,possession,but,\n1,5:50,B,6,tir,but,\n")
    S = compute(rows)
    assert 'Fins des 30 s' not in build(S, events=rows)
    assert 'fin des 30 s' not in ' '.join(insights(S))


def test_other_team_possessions_uncoded_dash():
    rows, _ = load_events(HEAD + "1,7:30,A,5,possession,fin_30s,\n1,6:00,B,4,tir,but,\n1,5:00,A,5,tir,arret,\n")
    S = compute(rows)
    assert S['possessions_inconnues'] == ['B']
    cmp = _cmp(build(S, events=rows))
    assert _row(cmp, 'Fins des 30 s (hors pertes)') == ['1', '–']


def test_p2_212_losses_outside_possession_periods_explained():
    rows, _ = load_events(HEAD + "1,7:00,A,5,possession,but,\n1,6:50,A,5,tir,but,\n1,6:00,A,4,possession,tir_rate,\n"
                          "1,5:50,A,4,tir,arret,\n1,5:00,B,6,possession,but,\n1,4:50,B,6,tir,but,\n2,4:00,A,7,perte,,\n")
    S = compute(rows)
    assert S['equipes']['A']['pertes'] == 1
    line = next(l for l in insights(S) if 'perd le ballon' in l and 'Équipe A' in l)
    assert '0 perte sur 2 possessions ; 1 autre perte codée dans des périodes sans possession codée, hors de ce %' in line
