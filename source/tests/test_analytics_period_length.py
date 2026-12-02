"""Durée de période paramétrable (jeunes 4 x 7 / 4 x 6, prolongations) : temps de jeu et chronologie justes."""
import pytest

from analytics.cli import generate_report
from analytics.events import compute, elapsed, load_events, parse_period_length

CSV = """periode,chrono,equipe,joueur,type,issue,situation
1,7:00,A,5,entree,,
2,7:00,A,5,tir,but,jeu_place
"""


def test_elapsed_uses_period_and_overtime_lengths():
    assert elapsed(2, 7 * 60, 7 * 60) == 7 * 60
    assert elapsed(5, 0, 7 * 60, 3 * 60) == 4 * 7 * 60 + 3 * 60
    assert elapsed(6, 3 * 60, 7 * 60, 3 * 60) == 4 * 7 * 60 + 3 * 60
    assert elapsed(2, 480) == 480  # défaut 8 min inchangé


def test_playing_time_with_seven_minute_periods():
    events, errors = load_events(CSV, period_s=420)
    assert not errors
    S = compute(events)
    # Titulaire entrée à 7:00 en P1, jamais sortie, dernière période codée P2 : 14 min, pas 16.
    assert S['joueuses'][('A', '5')]['minutes'] == pytest.approx(14.0)
    assert S['bornes_periodes'][2] == (420, 840)


def test_default_eight_minutes_still_overestimates_short_periods():
    events, _ = load_events(CSV)
    S = compute(events)
    assert S['joueuses'][('A', '5')]['minutes'] == pytest.approx(15.0)  # 7:00 restant lu sur 8 min : fin de P2 à 16:00


def test_clock_beyond_period_length_is_rejected():
    events, errors = load_events("periode,chrono,equipe,joueur,type,issue\n1,7:30,A,5,tir,but\n5,3:30,A,5,tir,but\n",
                                 period_s=420, overtime_s=180)
    assert not events and len(errors) == 2
    assert 'période de 7:00' in errors[0] and 'période de 3:00' in errors[1]


def test_parse_period_length():
    assert parse_period_length('') is None
    assert parse_period_length('7') == 420
    assert parse_period_length('6:00') == 360
    assert parse_period_length('3') == 180
    assert parse_period_length('420s') == 420
    with pytest.raises(ValueError):
        parse_period_length('30')


def test_report_timeline_uses_real_period_bounds():
    html, errors = generate_report(CSV, period_s=420)
    assert not errors and 'P2' in html


def test_verified_events_fallback_never_exceeds_period_length():
    from types import SimpleNamespace as N
    from analytics.app_bridge import app_events_to_rows
    goal = N(event_type='goal', second=430.0, context_meta=None, player=None, note='')
    rows = app_events_to_rows([goal], period_s=420)
    assert rows[0]['periode'] == 2 and rows[0]['chrono'] == '6:50'
    rows = app_events_to_rows([goal], period_bounds=[(0, 100), (200, 300)], period_s=420)
    assert rows[0]['periode'] == 2 and rows[0]['chrono'] == '0:00'
    mid = N(event_type='goal', second=250.0, context_meta=None, player=None, note='')
    assert app_events_to_rows([mid], period_bounds=[(0, 100), (200, 300)], period_s=420)[0]['chrono'] == '3:30'


def test_clock_with_seconds_over_59_is_rejected_not_reinterpreted():
    csv_text = "periode,chrono,equipe,joueur,type,issue,situation\n1,1:75,A,5,tir,but,jeu_place\n1,0:59.5,A,5,tir,arret,jeu_place\n"
    events, errors = load_events(csv_text)
    # « 1:75 » n'est pas lu comme 2:15 sans le dire : ligne rejetée et listée.
    assert len(events) == 1 and events[0]['chrono'] == 59.5
    assert len(errors) == 1 and errors[0].startswith('ligne 2') and '59' in errors[0]


def test_coding_save_and_import_accept_clock_of_longer_periods():
    from analytics.app_bridge import merge_csv_files, validate_payload
    ev_ = [dict(periode=1, chrono='9:30', equipe='A', joueur='5', type='tir', issue='but')]
    # Durée envoyée avec le codage, puis durée réglée du match : 9:30 restant valide en périodes de 10 min.
    assert not validate_payload({'events': ev_, 'duree_periode': 10})[2]
    assert not validate_payload({'events': ev_}, 600, None)[2]
    assert validate_payload({'events': ev_})[2]  # 8 min par défaut : refusé, listé
    csv_text = 'periode,chrono,equipe,joueur,type,issue\n1,9:30,A,5,tir,but\n'
    _, parsed, errors, _ = merge_csv_files([('a.csv', csv_text)], period_s=600)
    assert len(parsed) == 1 and not errors
    assert not merge_csv_files([('a.csv', csv_text)])[1]
