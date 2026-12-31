"""P3-2426 (sonde 682) : laboratoire de performance d'un match à feuille de totaux seule : « Les statistiques codées ou importées
(0 action(s)) sont dans le rapport statistique complet » — la feuille importée (4 joueuses) y est pourtant ; dit maintenant."""
import pathlib, shutil, subprocess

import pytest

JS = pathlib.Path(__file__).resolve().parents[1] / "static" / "elite-analyst.js"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_libelle_feuille_de_totaux_sans_action():
    src = JS.read_text(encoding="utf-8")
    start = src.index("const notTagged=")
    expr = src[start + len("const notTagged="):src.index(";\n", start)]
    script = ("const esc=String;const run=(cs)=>" + expr + ";"
              "console.log(run({actions:0,players:4,report_url:'/r'}));console.log(run({actions:12,players:0,report_url:'/r'}));")
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout.splitlines()
    assert "feuille de totaux importée, 4 joueuse(s), sans action codée" in out[0] and "0 action(s)" not in out[0]
    assert "12 action(s)" in out[1]
