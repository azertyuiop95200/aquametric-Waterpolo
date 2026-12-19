"""P2-691 : timeline XML avec repères de période COURTS (bouton « Q2 » tapé au début de la période, pas un segment
tenu sur toute la période). Avant : les actions hors de ces repères de 0–5 s étaient toutes rejetées « periode
manquante » (ou un repère de durée nulle devenait lui-même une action rejetée) alors que le codeur avait daté les
périodes. Chaque repère ouvre désormais sa période jusqu'au suivant, dit « à vérifier » ; jamais de calcul de durée."""
from analytics.app_bridge import merge_csv_files
from tests.test_analytics_timeline_xml import _instance, _xml


def _shot(start, clock, team='A'):
    return _instance(start, 'Shot', [('Clock', clock), ('Team', team), ('Result', 'Goal')], end=start + 5)


def test_short_period_markers_open_their_period_until_the_next_one():
    raw = _xml(_instance(5, 'Q1', [], end=10), _shot(40, '7:20'), _shot(200, '2:00', 'B'),
               _instance(300, 'Q2', [], end=300), _shot(340, '7:30', 'B'), _shot(500, '1:10'))
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], conflicts=conflicts)
    assert not errors, errors
    assert sorted((e['periode'], e['equipe']) for e in parsed) == [(1, 'A'), (1, 'B'), (2, 'A'), (2, 'B')]
    hits = [c for c in conflicts if 'repères de début de période' in c]
    assert len(hits) == 1 and '4 actions' in hits[0] and 'à vérifier' in hits[0], conflicts


def test_action_before_the_first_marker_is_still_rejected():
    raw = _xml(_shot(2, '7:50'), _instance(5, 'Q1', [], end=6), _shot(40, '7:20'))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert [e['periode'] for e in parsed] == [1]
    assert len(errors) == 1 and 'periode manquante' in errors[0], errors


def test_markers_out_of_order_date_nothing():
    raw = _xml(_instance(5, 'Q2', [], end=6), _shot(40, '7:20'), _instance(300, 'Q1', [], end=301), _shot(340, '7:30'))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not parsed and errors and 'periode' in errors[0], errors  # aucune période déduite d'un ordre incohérent


def test_long_segments_keep_the_containment_rule():
    raw = _xml(_instance(0, 'Q1', [], end=280), _shot(40, '7:20'), _instance(300, 'Q2', [], end=305), _shot(400, '6:00'))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert [e['periode'] for e in parsed] == [1]  # mélange segment long / repère court : seul le contenu est daté
    assert len(errors) == 1 and 'periode manquante' in errors[0], errors


def test_action_period_label_still_wins_over_the_start_marker():
    raw = _xml(_instance(5, 'Q1', [], end=5),
               _instance(40, 'Shot', [('Period', '2'), ('Clock', '7:20'), ('Team', 'A'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not errors and parsed[0]['periode'] == 2


def test_unused_markers_are_named_in_the_refusal_p2_692():
    """P2-692 : repères posés mais inutilisables -> le refus le dit (avant : « ajouter des groupes Period »)."""
    raw = _xml(_instance(5, 'Q2', [], end=6), _shot(40, '7:20'), _instance(300, 'Q1', [], end=301), _shot(340, '7:30'))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not parsed and len(errors) == 1, errors
    assert 'repères de période de la timeline non utilisés (2 à 5 s, 1 à 300 s)' in errors[0], errors
    assert 'désordre' in errors[0] and 'ajouter des groupes de libellés' not in errors[0], errors


def test_unused_long_segments_are_named_too_p2_692():
    raw = _xml(_instance(0, 'Q1', [], end=100), _shot(200, '7:20'))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not parsed and 'aucune action ne commence à l\'intérieur' in errors[0], errors
