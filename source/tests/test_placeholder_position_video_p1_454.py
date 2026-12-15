"""P1-454 : x / y / video_s « - », « n/a », « ? » (valeur non relevée écrite) : la ligne de TIR entière était rejetée
(« x illisible ») et le BUT disparaissait du score. Maintenant position / instant vidéo vides, tir gardé."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


@pytest.mark.parametrize('value', ['-', '—', 'n/a', '?', 'N/A'])
def test_goal_kept_without_position_or_video(value):
    text, _, errors, _ = merge_csv_files(
        [('x.csv', f'periode;chrono;equipe;joueur;type;issue;x;y;video_s\n1;5:00;A;7;tir;but;{value};{value};{value}\n')])
    assert not errors
    (row,) = csv.DictReader(io.StringIO(text))
    assert (row['issue'], row['x'], row['y'], row['video_s']) == ('but', '', '', '')


def test_real_values_unchanged_and_garbage_still_rejected():
    text, _, errors, _ = merge_csv_files(
        [('x.csv', 'periode;chrono;equipe;joueur;type;issue;x;y;video_s\n1;5:00;A;7;tir;but;3,5;4;12.5\n'
                   '1;4:00;A;8;tir;but;abc;1;\n')])
    (row,) = csv.DictReader(io.StringIO(text))
    assert (row['x'], row['y'], row['video_s']) == ('3.5', '4', '12.5')
    assert len(errors) == 1 and 'x illisible' in errors[0]
