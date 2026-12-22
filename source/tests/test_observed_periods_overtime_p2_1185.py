"""P2-1185 : « Format vidéo observé : 5 périodes observées (P1, P2, P3, P4, P5) » (mesures automatiques) : la
5e période lue au tableau est une prolongation, dite « Prol. 1 » comme dans le rapport."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = (Path(__file__).resolve().parents[1] / "static" / "automatic-video-measurements.js").read_text(encoding="utf-8")


def test_observed_periods_label_source():
    assert "observedPeriods.map(p=>(+p>4&&+p<9)?`Prol. ${+p-4}`:`P${p}`)" in JS


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_observed_periods_label_runs():
    expr = "[1,2,3,4,5,6].map(p=>(+p>4&&+p<9)?`Prol. ${+p-4}`:`P${p}`).join(', ')"
    out = subprocess.run(["node", "-e", f"console.log(JSON.stringify({expr}))"], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == "P1, P2, P3, P4, Prol. 1, Prol. 2"
