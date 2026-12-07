"""P3-37 : global Jinja ``pct()`` — pourcentages des pages secondaires à la française (« 13 % », « 33,3 % »),
arrondis moitié vers le haut, et « — » au lieu de « —% » quand la valeur manque."""
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from services.rating_labels import install_rating_labels, pct

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
FIXED = (
    "analysis_library.html",
    "_analysis_scoring_patterns.html",
    "premium_analysis_library.html",
    "premium_analysis_library_detail.html",
    "premium_national_teams.html",
    # P3-38 : pages URL / scouting / simulation / profils / prospects / session vidéo
    "url_analysis.html",
    "scouting_detail.html",
    "match_simulation.html",
    "player_intelligence.html",
    "player_intelligence_detail.html",
    "unified_player_profile.html",
    "prospect_detail.html",
    "video_session_elite.html",
    # P3-39 : ancien rapport (masqué) et fiche bibliothèque « ultimate »
    "analysis_result.html",
    "analysis_library_ultimate_detail.html",
)


def test_conditional_percent_suffix_replaced():
    """« {{x if x is not none else '—'}}{% if x is not none %}%{% endif %} » → pct(x) (P3-39)."""
    for name in FIXED:
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        assert "%{% endif %}" not in src, name


def test_pct_formats():
    assert pct(None) == "—"
    assert pct("") == "—"
    assert pct(float("nan")) == "—"
    assert pct(0) == "0 %"
    assert pct(12.5, 0) == "13 %"
    assert pct(37.5, 0) == "38 %"
    assert pct(40) == "40 %"
    assert pct(40.0) == "40 %"
    assert pct(33.333) == "33,3 %"
    assert pct(12.25, 1) == "12,3 %"


def test_pct_installed_globally():
    env = Environment()
    install_rating_labels(env)
    assert env.from_string("{{ pct(x) }}").render(x=None) == "—"
    assert env.from_string("{{ pct(x) }}").render(x=62.5) == "62,5 %"


def test_fixed_templates_no_raw_percent_suffix():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)))
    install_rating_labels(env)
    for name in FIXED:
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        # plus de « 33.3% » ni « —% » (les largeurs CSS « width:{{x}}% » restent permises)
        assert not re.search(r"(?<!width:)(?<!height:)\{\{[^{}]*\}\}%", src), name
        assert "pct(" in src, name
        env.parse(src)  # gabarit toujours valide


def test_route_environments_install_pct():
    for name in ("analysis_library_product_routes.py", "analysis_library_routes_v2.py", "premium_product_routes.py",
                 "url_analysis_routes.py", "evidence_coverage_routes.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        assert "install_rating_labels(TEMPLATES.env)" in src, name
