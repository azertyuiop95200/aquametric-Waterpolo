"""P2-25 : résumé pur de l'analyse tactique Tracking 3D rattachée à un match."""
from services.tactics_link import section_html, summarize

TACTIQUE = {"couverture_pct": 42.0, "observations": ["Nice défend en <zone> sur 60 % des attaques."] * 15,
            "equipes": {"Nice": {"systemes_defensifs": [{"systeme": "zone", "part_pct": 60.0}],
                                 "situations_attaque_pct": {"attaque placée": 70.0, "contre-attaque": 12.0}},
                        "Lille": {}}}


def test_summarize_and_section_are_escaped_and_marked_to_verify():
    s = summarize(TACTIQUE)
    assert s["observations_total"] == 15 and len(s["observations"]) == 12 and s["couverture_pct"] == 42.0
    html = section_html(s, job_title="Q1 <Granville>", job_url="/tracking-3d/jobs/3", report_url=None)
    assert 'id="tactique"' in html and "à vérifier" in html and "conclusions provisoires" in html
    assert "&lt;zone&gt;" in html and "<zone>" not in html and "&lt;Granville&gt;" in html
    assert "zone (60 %)" in html and "contre-attaque 12 %" in html
    assert "Lille</td><td style=\"text-align:left\">non mesuré" in html     # absent ≠ zéro
    assert "… et 3 autre(s)" in html and "Télécharger" not in html


def test_summarize_rejects_empty_or_unreadable():
    assert summarize(None) is None and summarize([]) is None
    assert summarize({"couverture_pct": 0, "observations": [], "equipes": {}}) is None
    s = summarize({"observations": ["x"]})
    assert s["couverture_pct"] is None and "non mesuré du temps" in section_html(s, job_title="", job_url="/j", report_url="/r")
