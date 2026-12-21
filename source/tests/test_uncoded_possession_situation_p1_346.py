"""P1-346 : import de deux fichiers d'un même match, l'un avec la colonne « situation » (P1-P2), l'autre sans (P3-P4).
Les POSSESSIONS du second étaient « jeu placé » (cellule vide = défaut) : le nombre de contre-attaques (P1-P2 seulement)
était présenté comme un total mesuré et le tableau « lecture du codage par situation » les rangeait en jeu placé."""
from analytics.app_bridge import coding_summary, merge_csv_files
from analytics.events import NOT_CODED, compute, load_events
from analytics.report import build

WITH_SIT = ("periode,chrono,equipe,joueur,type,issue,situation\n1,07:50,A,,possession,but,contre_attaque\n"
            "1,07:40,A,4,tir,but,contre_attaque\n2,05:00,A,,possession,perte,jeu_place\n")
NO_SIT = ("periode,chrono,equipe,joueur,type,issue\n3,06:10,A,,possession,but\n3,06:00,A,4,tir,but\n"
          "4,02:00,B,,possession,perte\n")


def _merge(files):
    conflicts = []
    text, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
    assert not errors, errors
    return text, parsed, conflicts


def test_possessions_of_a_source_without_situation_are_not_set_play():
    for files in ([("p12.csv", WITH_SIT), ("p34.csv", NO_SIT)], [("p34.csv", NO_SIT), ("p12.csv", WITH_SIT)]):
        text, parsed, conflicts = _merge(files)
        late = [e for e in parsed if e['periode'] >= 3]
        assert late and all(e['situation'] == NOT_CODED for e in late)
        assert next(e for e in parsed if e['periode'] == 2)['situation'] == 'jeu_place'
        assert any("1 tir et 2 possessions sans situation codée (p34.csv)" in c for c in conflicts), conflicts


def test_counter_attack_count_is_a_minimum_when_some_possessions_are_uncoded():
    text, _, _ = _merge([("p12.csv", WITH_SIT), ("p34.csv", NO_SIT)])
    events, _ = load_events(text)
    S = compute(events)
    A = S['equipes']['A']
    assert A['contre_attaques'] == 1 and A['contre_attaques_possessions_non_codees'] == 1
    assert S['equipes']['B']['contre_attaques_possessions_non_codees'] == 1
    html = build(S, events=events)
    assert 'Contre-attaques (minimum : possessions sans situation)' in html
    assert 'au moins 1 contre-attaque' in html
    assert '1/1 (minimum)' in html


def test_coded_situation_table_lists_uncoded_possessions_apart():
    text, _, _ = _merge([("p12.csv", WITH_SIT), ("p34.csv", NO_SIT)])
    summ = coding_summary(text)
    rows = {r['situation']: r['teams'] for r in summ['situations']}
    assert rows['jeu_place']['A']['possessions'] == 1
    assert rows[NOT_CODED]['A']['possessions'] == 1 and rows[NOT_CODED]['A']['buts'] == 1
    assert rows[NOT_CODED]['B']['possessions'] == 1


def test_all_possessions_coded_nothing_changes():
    events, _ = load_events(WITH_SIT)
    S = compute(events)
    assert S['equipes']['A']['contre_attaques_possessions_non_codees'] == 0
    html = build(S, events=events)
    assert 'minimum : possessions sans situation' not in html and '(minimum)' not in html


def test_goals_conceded_on_counter_attack_is_a_minimum_when_opponent_possessions_are_uncoded():
    text, _, _ = _merge([("p12.csv", WITH_SIT), ("p34.csv", NO_SIT)])
    events, _ = load_events(text)
    html = build(compute(events), events=events)
    row = html.split('Buts encaissés en contre-attaque', 1)[1].split('</tr>', 1)[0]
    # A : B a 1 possession sans situation -> minimum ; B : A a 1 possession sans situation -> minimum.
    assert row.count('(minimum)') == 2, row
    events, _ = load_events(WITH_SIT)
    html = build(compute(events), events=events)
    assert '(minimum)' not in html.split('Buts encaissés en contre-attaque', 1)[1].split('</tr>', 1)[0]
