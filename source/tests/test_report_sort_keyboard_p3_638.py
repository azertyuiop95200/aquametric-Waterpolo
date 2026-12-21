"""P3-638 : tri des tableaux du rapport statistique (« Cliquer sur un en-tête pour trier ») inaccessible au clavier
(en-têtes non atteignables au Tab, sens non annoncé) et valeurs non mesurées « – » comparées comme du texte aux
nombres (ordre incohérent). En-têtes focalisables, Entrée / Espace, aria-sort ; « – » toujours en fin de tableau."""
import json
import shutil
import subprocess

import pytest

from analytics.report import SORT_JS


def test_headers_keyboard_reachable_and_sort_state_announced():
    assert "th.tabIndex=0" in SORT_JS and "aria-sort" in SORT_JS
    assert "e.key==='Enter'||e.key===' '" in SORT_JS and "e.preventDefault()" in SORT_JS
    assert "v==='–'" in SORT_JS          # non mesuré : jamais trié comme un nombre ni comme du texte


def _chromium_available():
    node = shutil.which("node")
    if not node:
        return False
    r = subprocess.run([node, "-e", "require('playwright')"], capture_output=True)
    if r.returncode != 0:
        r = subprocess.run(["bash", "-lc", "NODE_PATH=$(npm root -g) node -e \"require('playwright')\""],
                           capture_output=True)
    return r.returncode == 0


@pytest.mark.skipif(not _chromium_available(), reason="Chromium / Playwright absent")
def test_keyboard_sort_in_chromium(tmp_path):
    page = tmp_path / "t.html"
    page.write_text('<table class="sortable"><thead><tr><th>Joueuse</th><th>Buts</th></tr></thead><tbody>'
                    '<tr><td>A #4</td><td>2</td></tr><tr><td>A #5</td><td>–</td></tr>'
                    '<tr><td>B #7</td><td>10</td></tr><tr><td>B #9</td><td>0</td></tr></tbody></table>'
                    f'<script>{SORT_JS}</script>', encoding="utf-8")
    script = tmp_path / "t.js"
    script.write_text("""const { chromium } = require('playwright');
(async () => { const b = await chromium.launch(); const p = await b.newPage(); await p.goto(process.argv[2]);
const col = () => p.evaluate(() => [...document.querySelectorAll('tbody tr')].map(r => r.cells[1].innerText).join(','));
const sortAttr = () => p.evaluate(() => document.querySelectorAll('th')[1].getAttribute('aria-sort'));
await p.keyboard.press('Tab'); await p.keyboard.press('Tab'); const out = {};
out.focus = await p.evaluate(() => document.activeElement.innerText);
await p.keyboard.press('Enter'); out.asc = [await col(), await sortAttr()];
await p.keyboard.press(' '); out.desc = [await col(), await sortAttr()];
console.log(JSON.stringify(out)); await b.close(); })();""", encoding="utf-8")
    r = subprocess.run(["bash", "-lc", f"NODE_PATH=$(npm root -g) node {script} file://{page}"],
                       capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["focus"] == "Buts"
    assert out["asc"] == ["0,2,10,–", "ascending"]
    assert out["desc"] == ["10,2,0,–", "descending"]
