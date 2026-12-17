"""P1-582 : une période « 1e309 » / « inf » dans un fichier importé faisait planter l'import (OverflowError -> 500)
dans le contrôle du chrono croissant ; la ligne est rejetée et signalée, le reste du fichier est importé."""
import pytest

from analytics.app_bridge import merge_csv_files

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


@pytest.mark.parametrize('period', ['1e309', 'inf', '-inf', '1E999'])
def test_overflowing_period_is_rejected_not_crashing(period):
    text = HEAD + f'1,7:00,A,4,tir,but\n{period},6:00,A,5,tir,but\n1,5:00,A,6,tir,but\n'
    out = merge_csv_files([('m.csv', text)])
    kept, errors = out[0], out[2]
    assert kept.count('tir,but') == 2
    assert any('ligne 3' in e and 'periode illisible' in e for e in errors)
