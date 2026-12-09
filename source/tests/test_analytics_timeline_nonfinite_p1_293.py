"""P1-293 : instants « inf » / « 1e999 » d'une timeline XML = instant illisible, jamais un but perdu ni une période inventée."""
from analytics.app_bridge import merge_csv_files
from analytics.timeline_xml import timeline_to_csv


def _inst(start, end, code, labels):
    body = ''.join(f'<label><group>{g}</group><text>{t}</text></label>' for g, t in labels)
    return f'<instance><start>{start}</start><end>{end}</end><code>{code}</code>{body}</instance>'


def _goal(start, end):
    return _inst(start, end, 'Shot', [('Team', 'A'), ('Period', '1'), ('Clock', '7:00'), ('Player', '5'), ('Result', 'goal')])


def test_infinite_start_keeps_goal_without_video_instant():
    for start, end in (('inf', 'inf'), ('1e999', '2e999'), ('Infinity', '5')):
        xml = ('<file>' + _goal(start, end) + _inst('20', '25', 'Shot', [('Team', 'B'), ('Period', '1'), ('Clock', '6:00'),
                                                                         ('Player', '4'), ('Result', 'miss')]) + '</file>')
        text, _rows, errors, _dup = merge_csv_files([('t.xml', xml.encode())])
        lines = text.splitlines()[1:]
        assert errors == [], (start, errors)
        assert len(lines) == 2, (start, lines)
        goal = next(line for line in lines if ',A,5,' in line)
        assert ',but,' in goal and 'inf' not in goal


def test_period_segment_with_infinite_end_dates_nothing():
    xml = '<file>' + _inst('0', 'inf', 'Q1', []) + _inst('5', '6', 'Shot', [('Team', 'A'), ('Clock', '7:00'),
                                                                           ('Player', '5'), ('Result', 'goal')]) + '</file>'
    notices = []
    text = timeline_to_csv(xml.encode(), [], notices=notices)
    header, *rows = text.splitlines()
    assert 'periode' not in header.split(',')  # aucune période déduite d'un segment sans fin
    assert not any('segments de période' in n for n in notices)
