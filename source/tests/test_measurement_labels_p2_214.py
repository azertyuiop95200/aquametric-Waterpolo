"""P2-214 : la page résultat affichait des clés internes brutes (« readiness SPARSE », « player attribution pct »,
« mode terminal-action proxy », « tone warning ») dans les tableaux de mesures."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from jinja2 import Environment, FileSystemLoader

from services.measurement_report import LABELS, build_detailed_evaluation, observed_report


def _keys(value, out):
    if isinstance(value, dict):
        for key, item in value.items():
            out.add(key)
            _keys(item, out)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _keys(item, out)
    return out


def test_every_key_of_the_measurement_tables_has_a_french_label():
    report = {**observed_report([]), "evaluation": build_detailed_evaluation([], role="")}
    missing = sorted(k for k in _keys(report, set()) if k not in LABELS)
    assert missing == []


def test_internal_values_are_translated_in_the_rendered_table():
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    macro = env.from_string("{% from 'measurement_tables.html' import render %}{{ render(data, labels) }}")
    html = macro.render(data=observed_report([]), labels=LABELS)
    for raw in ("readiness", "SPARSE", "player attribution pct", "terminal-action proxy", "event count",
                "located pct", "shot speed kmh avg", ">neutral<", ">warning<"):
        assert raw not in html, raw
    assert "Niveau de couverture" in html and "Insuffisante" in html
    assert "Estimée par les actions de fin de possession" in html and "Neutre" in html
    # Une valeur textuelle sans traduction reste affichée telle quelle.
    assert "Échantillon encore à densifier" in html
