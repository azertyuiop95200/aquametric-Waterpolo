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
    assert "… et 3 autres dans" in html and "Télécharger" not in html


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
    assert "non renseignée" in html and "0,80" in html and "0.80" not in html and "&lt;longue&gt;" in html
    assert actions_html([], job_url="/j") == ""
    text = actions_csv(events)
    assert text.splitlines()[0].startswith("t_fichier;t_youtube;type") and ";Gemini;" in text and ";suivi;" in text


def test_offset_parsing_and_alignment_never_guessed():
    from services.tactics_link import parse_offset, timeline_alignment, timeline_rows
    import pytest
    assert parse_offset("") is None and parse_offset(" 12,5 ") == 12.5 and parse_offset("-30") == -30.0
    for bad in ("abc", "99999", "nan"):
        with pytest.raises(ValueError):
            parse_offset(bad)
    events = [{"t_fichier": 10.0, "t_youtube": 70.0, "type": "tir", "equipe": "Blancs", "team": "A", "acteur": "7",
               "source": "both", "confiance": 0.8},
              {"t_fichier": 20.0, "t_youtube": None, "type": "passe", "equipe": "", "source": "tracking"}]
    # aucune information : rien n'est placé, l'instant de la tâche est écrit
    none = timeline_rows(events, timeline_alignment(match_youtube_id="abc", job_youtube_id=""))
    assert [r["second"] for r in none] == [None, None]
    assert "1:10" in none[0]["detail"] and "non aligné" in none[0]["detail"]
    # même vidéo YouTube : temps YouTube uniquement (l'action sans temps YouTube reste non placée)
    same = timeline_rows(events, timeline_alignment(match_youtube_id="abc", job_youtube_id="abc"))
    assert [r["second"] for r in same] == [70.0, None]
    assert same[0]["team"] == "Blancs (nom Tracking 3D)" and "confiance 0,80" in same[0]["detail"]
    # décalage saisi : temps YouTube s'il existe, sinon temps du fichier ; instant négatif = non placé
    off = timeline_rows(events, timeline_alignment(offset_s=-15.0))
    assert [r["second"] for r in off] == [55.0, 5.0]
    neg = timeline_rows(events, timeline_alignment(offset_s=-60.0))
    assert [r["second"] for r in neg] == [10.0, None]
    assert "confiance non renseignée" in off[1]["detail"]


def test_unified_timeline_keeps_auto_actions_as_candidates():
    from services.unified_timeline import unified_timeline, SOURCE_CANDIDATE
    ut = unified_timeline(coded=[{"video_s": 60, "type": "but", "equipe": "A", "periode": 1, "chrono": "7:00"}],
                          auto_actions=[{"second": 30.0, "action": "tir", "team": "Blancs (nom Tracking 3D)",
                                         "who": "7", "detail": "suivi"},
                                        {"second": None, "action": "passe", "team": "", "who": "", "detail": "x"}])
    assert [r["action"] for r in ut["rows"]] == ["tir", "but", "passe"]
    assert ut["rows"][0]["source"] == SOURCE_CANDIDATE and ut["counts"][SOURCE_CANDIDATE] == 2 and ut["untimed"] == 1


def test_team_map_only_when_specified():
    from services.tactics_link import team_map, timeline_rows, timeline_alignment
    assert team_map(None, ("GWP", "CNM")) == {} and team_map("x", ("GWP", "CNM")) == {}
    assert team_map("A", ("GWP", "CNM")) == {"A": "GWP", "B": "CNM"}
    assert team_map("B", ("GWP", "CNM")) == {"A": "CNM", "B": "GWP"}
    events = [{"t_youtube": 5.0, "type": "tir", "equipe": "Bleus", "team": "B"},
              {"t_youtube": 6.0, "type": "passe", "equipe": "Indéterminée", "team": None}]
    rows = timeline_rows(events, timeline_alignment(offset_s=0), team_map("B", ("GWP", "CNM")))
    assert [r["team"] for r in rows] == ["GWP", "Indéterminée"]
    raw = timeline_rows(events, timeline_alignment(offset_s=0))
    assert [r["team"] for r in raw] == ["Bleus (nom Tracking 3D)", "Indéterminée"]


def test_alignment_on_youtube_parts_uses_known_part_start_only():
    from services.tactics_link import timeline_alignment, timeline_rows
    parts = [{"video_id": "p1", "start_s": 0.0}, {"video_id": "p2", "start_s": 1200.0}, {"video_id": "p3", "start_s": None}]
    ev = [{"t_youtube": 30.0, "type": "tir"}]
    a2 = timeline_alignment(match_youtube_id="p1", job_youtube_id="p2", youtube_parts=parts)
    assert a2["mode"] == "same_youtube" and "partie 2" in a2["label"]
    assert timeline_rows(ev, a2)[0]["second"] == 1230.0
    a3 = timeline_alignment(match_youtube_id="p1", job_youtube_id="p3", youtube_parts=parts)
    assert a3["mode"] == "none" and timeline_rows(ev, a3)[0]["second"] is None
    assert "partie 3" in timeline_rows(ev, a3)[0]["detail"]
    # un décalage saisi l'emporte
    assert timeline_rows(ev, timeline_alignment(offset_s=10, job_youtube_id="p3", youtube_parts=parts))[0]["second"] == 40.0
