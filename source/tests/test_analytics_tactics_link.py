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


def test_actions_section_and_csv_are_candidates():
    from services.tactics_link import actions_csv, actions_html
    events = [{"t_fichier": 12.0, "t_youtube": 75.5, "type": "Tir", "equipe": "Bleus", "acteur": "", "bonnet_gemini": 7,
               "source": "gemini", "confiance": 0.8},
              {"t_fichier": 20.0, "t_youtube": None, "type": "Passe <longue>", "equipe": None, "acteur": "A4",
               "source": "tracking", "confiance": None}]
    html = actions_html(events, job_url="/tracking-3d/jobs/9")
    assert 'id="actionsAuto"' in html and "candidats à vérifier" in html and "jamais comptés" in html
    assert "1:15" in html and "0:20" in html and ">7<" in html and "indéterminée" in html
    assert "non renseignée" in html and "0.80" in html and "&lt;longue&gt;" in html
    assert actions_html([], job_url="/j") == ""
    text = actions_csv(events)
    assert text.splitlines()[0].startswith("t_fichier;t_youtube;type") and ";Gemini;" in text and ";suivi;" in text
