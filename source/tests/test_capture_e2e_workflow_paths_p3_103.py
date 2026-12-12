"""P3-103 : déclencheurs du contrôle de bout en bout de la capture navigateur (`live-browser-capture-e2e.yml`).

Après les fusions de P3-1, la liste `paths` citait 4 fichiers supprimés (V11, V12, V13, V15) et oubliait les couches
encore servies (base `capture_turbo_routes.py`, V7) : une modification de V7 ne relançait pas le contrôle. Garde :
chaque chemin listé existe, et chaque module `capture_turbo_routes*.py` de la chaîne est listé."""
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "live-browser-capture-e2e.yml"


def _paths():
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = data.get("on", data.get(True))  # YAML 1.1 : la clé « on » est lue comme True
    return on["push"]["paths"]


def test_every_listed_path_exists():
    missing = [p for p in _paths() if "*" not in p and not (REPO / p).exists()]
    assert missing == []


def test_every_capture_layer_triggers_the_e2e_check():
    listed = set(_paths())
    layers = sorted(f"source/{f.name}" for f in (REPO / "source").glob("capture_turbo_routes*.py"))
    assert layers and [p for p in layers if p not in listed] == []
