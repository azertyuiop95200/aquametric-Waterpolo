"""P2-968 : tri des tableaux du rapport : « – » toujours en dernier (cellule data-v=-999 comprise), colonne prise dans son propre tableau, « #2 » avant
« #10 », totaux d'équipe jamais mêlés aux joueuses, minutes triées avec leurs secondes."""
import json
import subprocess

import pytest

from analytics.box_score import render_html
from analytics.report import SORT_JS
from tests.test_report_sort_keyboard_p3_638 import _chromium_available

ROWS = [dict(equipe='A', joueur='10', buts=1, minutes=12.75), dict(equipe='A', joueur='2', buts=3, minutes=12.25), dict(equipe='B', joueur='4', buts=2, minutes=9.0)]


def test_team_totals_are_outside_the_sorted_body():
    page = render_html(ROWS, {'A': 'Granville', 'B': 'Cherbourg'})
    assert 'Total Granville' not in page[page.index('<tbody>'):page.index('</tbody>')]
    assert page.index('<tfoot>') < page.index('Total Granville') < page.index('</tfoot>')


@pytest.mark.skipif(not _chromium_available(), reason='Chromium / Playwright absent')
def test_sorting_two_tables_in_chromium(tmp_path):
    coded = ('<table class="sortable"><thead><tr><th>Joueuse</th><th>Pertes</th></tr></thead><tbody><tr><td>A #10</td><td data-v="2">2</td></tr>'
             '<tr><td>A #2</td><td data-v="-999">–</td></tr><tr><td>A #5</td><td data-v="0">0</td></tr></tbody></table>')
    page, script = tmp_path / 't.html', tmp_path / 't.js'
    page.write_text(coded + render_html(ROWS, {'A': 'Granville', 'B': 'Cherbourg'}) + f'<script>{SORT_JS}</script>', encoding='utf-8')
    script.write_text("""const { chromium } = require('playwright');
(async () => { const b = await chromium.launch(); const p = await b.newPage(); await p.goto(process.argv[2]);
const sort = (t, c, n) => p.evaluate(([t, c, n]) => { const T = document.querySelectorAll('table')[t]; const h = [...T.tHead.rows[0].cells].find(x => x.innerText.startsWith(c));
  h.click(); if (n > 1) h.click(); return [...T.tBodies[0].rows].map(r => (r.cells[0].innerText.match(/#\\d+/) || ['TOTAL'])[0]).join(','); }, [t, c, n]);
console.log(JSON.stringify([await sort(0, 'Pertes', 1), await sort(0, 'Pertes', 1), await sort(0, 'Joueuse', 1), await sort(1, 'Buts', 1), await sort(1, 'Min', 1)])); await b.close(); })();""",
                      encoding='utf-8')
    r = subprocess.run(['bash', '-lc', f'NODE_PATH=$(npm root -g) node {script} file://{page}'], capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout.strip().splitlines()[-1]) == ['#5,#10,#2', '#10,#5,#2', '#2,#5,#10', '#10,#4,#2', '#4,#2,#10']
