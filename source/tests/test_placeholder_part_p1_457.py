"""P1-457 : colonne « partie » (n° de partie vidéo) écrite « - » / « ? » / « n/a » (non relevée) : la ligne était rejetée
« partie illisible » -> le BUT disparaissait du score. L'événement est gardé (daté par période / chrono) ; dans un match en
plusieurs parties son instant vidéo, relatif à une partie inconnue, est retiré et signalé (jamais deviné)."""
import pytest

from analytics.app_bridge import merge_csv_files

H = 'periode;chrono;equipe;joueur;type;issue;video_s;partie\n'


@pytest.mark.parametrize('value', ['-', '—', '?', 'n/a', 'N/A', 'none'])
def test_placeholder_part_keeps_goal_single_video(value):
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('x.csv', H + f'1;5:00;A;7;tir;but;120;{value}\n')], conflicts=conflicts)
    assert not errors
    assert [(r['type'], r['issue'], r['video_s']) for r in rows] == [('tir', 'but', 120.0)]
    assert not conflicts


@pytest.mark.parametrize('value', ['-', '?', 'n/a'])
def test_placeholder_part_multi_video_drops_link_and_says_so(value):
    conflicts = []
    _, rows, errors, _ = merge_csv_files(
        [('x.csv', H + f'1;5:00;A;7;tir;but;120;{value}\n1;4:00;A;8;tir;but;30;2\n')],
        conflicts=conflicts, part_offsets=[0, 1000])
    assert not errors
    assert sorted((r['joueur'], r['video_s']) for r in rows) == [('7', None), ('8', 1030.0)]
    assert any('sans numéro de partie' in c and 'lien vidéo retiré' in c for c in conflicts), conflicts


def test_unreadable_part_still_refused():
    _, rows, errors, _ = merge_csv_files([('x.csv', H + '1;5:00;A;7;tir;but;120;deux\n')])
    assert not rows and 'partie « deux » illisible' in errors[0]
