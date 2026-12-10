"""P2-154 : évaluation des joueuses affichée en français, clés internes inchangées."""
from types import SimpleNamespace

from services.rating_labels import (
    DIMENSION_LABELS, confidence_label_fr, dimension_label, rating_band_label, role_label,
)
from services.ratings import DIMENSIONS, build_detailed_evaluation


def _ev(kind):
    return SimpleNamespace(event_type=kind, confidence="CONFIRMED", context_meta=None)


def test_toutes_les_dimensions_ont_un_libelle_francais():
    for d in DIMENSIONS:
        assert d in DIMENSION_LABELS
    assert dimension_label("attack") == "Attaque" and dimension_label("decision") == "Prise de décision"
    assert dimension_label("physical") == "Physique"
    assert dimension_label("inconnue_x") == "Inconnue x"


def test_confiance_et_bande_traduites_valeur_inconnue_conservee():
    assert confidence_label_fr("INSUFFICIENT DATA") == "Données insuffisantes"
    assert confidence_label_fr("LOW SAMPLE") == "Échantillon faible"
    assert confidence_label_fr("CONFIRMED") == "Confirmé"
    assert confidence_label_fr("ÉLEVÉE") == "ÉLEVÉE"
    assert confidence_label_fr("") == "—"
    assert rating_band_label("UNRATED") == "Non évaluée"


def test_poste_traduit_sans_deduction():
    assert role_label("AI to infer") == "Poste à confirmer"
    assert role_label("Goalkeeper") == "Gardienne"
    assert role_label("Ailière gauche") == "Ailière gauche"
    assert role_label("") == "Poste non renseigné"


def test_evaluation_textes_francais_et_cles_stables():
    empty = build_detailed_evaluation([])
    assert empty["confidence_label"] == "INSUFFICIENT DATA"
    assert "n'invente pas" in empty["summary"]
    assert empty["physical_note"].startswith("Non évaluée")

    one = build_detailed_evaluation([_ev("foul")])
    assert "1 action vérifiée ou taguée, 1 type d'action" in one["summary"]
    assert one["improvements"] == [
        "Revoir 1 action négative taguée ; l'échantillon est trop restreint pour une recommandation plus précise."
    ]

    many = build_detailed_evaluation([_ev("goal"), _ev("goal"), _ev("assist"), _ev("turnover"), _ev("bad_pass")])
    assert "5 actions vérifiées ou taguées, 4 types d'action" in many["summary"]
    assert any(s.startswith("Attaque : dimension appuyée") for s in many["strengths"])
    assert all("(s)" not in s for s in many["strengths"] + many["improvements"] + [many["summary"]])
    assert set(many["dimensions"]) == set(DIMENSIONS)


def test_categorie_et_pages_equipes_en_francais_p2_155():
    from pathlib import Path

    import jinja2

    from services.rating_labels import category_label, install_rating_labels

    assert category_label("Women") == "Féminin" and category_label("Men") == "Masculin"
    assert category_label("U17 F") == "U17 F"
    root = Path(__file__).resolve().parents[1] / "templates"
    env = jinja2.Environment(loader=jinja2.ChoiceLoader([
        jinja2.DictLoader({"base.html": "{% block content %}{% endblock %}"}),
        jinja2.FileSystemLoader(str(root)),
    ]))
    install_rating_labels(env)
    club = SimpleNamespace(id=4, name="CNM", country="France", division="", category="Women")
    team = SimpleNamespace(id=1, name="GWP", club=club, category="Women",
                           players=[SimpleNamespace(id=9, cap_number=3, name="Léa", primary_role="AI to infer")])
    request = SimpleNamespace(query_params={"club_exists": "4"})
    html = env.get_template("teams.html").render(request=request, teams=[team], clubs=[club])
    assert "Vos effectifs" in html and "Ce club existe déjà" in html
    assert '<option value="4" selected>' in html and 'value="Women">Féminin<' in html
    assert "Your squads" not in html
    html = env.get_template("team_detail.html").render(team=team)
    assert "Ajouter une joueuse" in html and "Poste à confirmer" in html and "/players/9" in html


def test_page_intelligence_du_match_titres_francais_p2_156():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "templates" / "match_intelligence.html").read_text(encoding="utf-8")
    for fr in ("Évaluation détaillée du match", "Ce qu’AquaMetric n’affirme pas",
               "Revoir les moments tactiques", "dimension_label(key)", "phase_label(s.phase)"):
        assert fr in text, fr
    for en in ("Detailed match evaluation", "What AquaMetric is not claiming", "Replay the tactical moments",
               "<span>Physical</span>", "Development review", "Loading match media"):
        assert en not in text, en


def test_moteur_tactique_en_francais_p2_158():
    from services.tactical_engine import analyze_match_tactics, summarize_phase

    def ev(kind, second, phase="auto", perspective="for"):
        return SimpleNamespace(event_type=kind, second=second, confidence="CONFIRMED",
                               context_meta=SimpleNamespace(phase_tag=phase, perspective=perspective))

    events = [ev("power_play_start", 10, "power_play"), ev("pass_complete", 13, "power_play"),
              ev("goal", 18, "power_play")] + [ev("turnover", 30 + i) for i in range(4)]
    report = analyze_match_tactics(SimpleNamespace(events=events))
    phases = {p["key"]: p for p in report["phases"]}
    assert phases["power_play"]["label"] == "Supériorité (6c5)"
    assert phases["power_play"]["summary"].startswith("1 séquence taguée · 1 avec un tir · 1 but · ")
    assert "La sécurité de la possession est à revoir" in [r["title"] for r in report["remarks"]]
    assert confidence_label_fr(report["confidence"]) != report["confidence"]
    text = " ".join([r["title"] + r["text"] + r["evidence"] for r in report["remarks"]] + report["limitations"]
                    + [h["label"] + h["detail"] for h in report["headline"]])
    for en in ("tagged", "goals", "losses", "sequences", "Formation labels"):
        assert en not in text, en
    assert summarize_phase("counterattack", []).startswith("Aucune séquence")
    empty = analyze_match_tactics(SimpleNamespace(events=[]))
    assert empty["remarks"][0]["evidence"] == "0 événement vérifié disponible."


def test_bibliotheque_tactique_en_francais_cles_stables_p2_159():
    from services.research_knowledge import TACTICAL_LIBRARY

    assert set(TACTICAL_LIBRARY) == {"even_attack", "even_defence", "power_play", "penalty_kill",
                                     "counterattack", "defensive_recovery"}
    for phase in TACTICAL_LIBRARY.values():
        assert set(phase) == {"principles", "patterns", "requires_tracking_for"}
        assert all(phase[k] for k in phase)
    assert "largeur et profondeur" in TACTICAL_LIBRARY["even_attack"]["principles"]
    assert "vitesse de nage" in TACTICAL_LIBRARY["counterattack"]["requires_tracking_for"]


def test_rapport_coach_en_francais_et_candidats_signales_p2_160():
    from services.event_labels import event_label
    from services.reporting import _executive_summary

    assert event_label("goal_candidate") == "But candidat (à vérifier)"
    assert event_label("shot_on_target_candidate").endswith("candidat à vérifier")
    text = _executive_summary({"goal": 3, "turnover": 2}, {"goal": 1}, {"event_count": 5, "confidence": "PRELIMINARY"},
                              {"goal_candidates": 1})
    assert "Le score tagué se lit actuellement 3–1." in text
    assert "2 pertes de possession vérifiées" in text and "préliminaire" in text
    assert "1 but candidat appuyé par le tableau d'affichage, à vérifier" in text
    assert "Tagged" not in text and "verified" not in text
    assert _executive_summary({}, {}, {}, {}).startswith("Le rapport est prêt")


def test_interpreteur_automatique_en_francais_p2_161():
    from pathlib import Path

    from services.autonomous_engine import build_auto_summary, infer_candidates

    summary = build_auto_summary([], [], [])
    assert summary["scientific_honesty"].startswith("Un but ne peut venir que")
    assert "tableau d'affichage" in summary["autonomy_level"]
    cands = infer_candidates([], [{"second": 42, "score": 0.9}])
    assert cands and cands[0].event_type == "unclassified_action_candidate"
    assert "jamais compté comme un but" in cands[0].summary
    text = (Path(__file__).resolve().parents[1] / "templates" / "autonomy.html").read_text(encoding="utf-8")
    assert "INTERPRÉTEUR AUTOMATIQUE" in text and "AUTONOMOUS INTERPRETER" not in text
    assert "event_label(c.event_type)" in text


def test_rapport_principal_libelles_francais_candidats_p2_162():
    from pathlib import Path

    import jinja2

    from services.rating_labels import install_rating_labels

    root = Path(__file__).resolve().parents[1]
    text = (root / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert 'event_type|replace("_"," ")' not in text
    assert "confidence_label_fr(c.confidence_label)" in text and "confidence_label_fr(p.confidence)" in text
    assert "install_rating_labels(TEMPLATES.env)" in (root / "analysis_product_routes.py").read_text(encoding="utf-8")
    portable = (root / "templates" / "analysis_report_portable.html").read_text(encoding="utf-8")
    assert "{{e.event_type}}" not in portable and "event_label(e.event_type)" in portable
    env = jinja2.Environment()
    install_rating_labels(env)
    out = env.from_string("{{ event_label(t) }} · {{ confidence_label_fr(c) }}").render(t="goal_candidate", c="LOW")
    assert out == "But candidat (à vérifier) · Confiance faible"


def test_dossier_joueuse_mercato_couverture_en_francais_p2_164():
    import re
    from pathlib import Path
    from types import SimpleNamespace as N

    import jinja2

    from services.advanced_metrics import METRIC_GROUPS, TARGET_ZONE_LABELS
    from services.rating_labels import (
        METRIC_GROUP_LABELS, METRIC_LABELS, evidence_label, install_rating_labels, metric_label, zone_label,
    )

    # Toutes les mesures et groupes affichés ont un libellé ; une valeur inconnue reste lisible (aucune déduction).
    for group, metrics in METRIC_GROUPS.items():
        assert group in METRIC_GROUP_LABELS
        for m in metrics:
            assert m in METRIC_LABELS
    for row in TARGET_ZONE_LABELS:
        for zone in row:
            assert zone_label(zone) != zone or zone == "centre"
    assert metric_label("shot_efficiency") == "efficacité au tir" and metric_label("x_y") == "x y"
    assert evidence_label("federation_official") == "fédération (officiel)" and evidence_label("rumour") == "rumeur"
    assert evidence_label("nouvelle_source") == "nouvelle source"
    assert evidence_label("single-stat public evidence") == "une seule statistique publique"

    root = Path(__file__).resolve().parents[1]
    env = jinja2.Environment(loader=jinja2.ChoiceLoader([
        jinja2.DictLoader({"base.html": "{% block content %}{% endblock %}"}),
        jinja2.FileSystemLoader(str(root / "templates")),
    ]))
    install_rating_labels(env)

    def text(html):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))

    pref = {"target": {"available": True, "label": "upper left", "share": 50, "located": 4},
            "side": {"available": False, "label": None, "share": None, "located": 1}}
    page = text(env.get_template("player_intelligence_detail.html").render(
        profile=N(canonical_name="Z", nationality=None, role="", confidence_score=0.7, current_club=None,
                  roster_status="france_history", current_national_team=None, roster_season=None, note="",
                  primary_source_url=None),
        snapshot=N(matches=1, goals=2, saves=0, sources=1, metrics=2),
        coverage=N(identity=True, roster=False, match_stats=True, video=False, advanced_ai=False),
        grouped=[], standalone=[], memberships=[], sources=[], transfers=[], metric_groups=METRIC_GROUPS,
        shot_map={"demo": False, "count": 1, "pool_bins": [[1]], "goal_bins": [[1]], "preferences": pref,
                  "confidence": 0.5}))
    assert "DOSSIER JOUEUSE" in page and "Haut gauche" in page and "1 tir localisé" in page
    assert "1 / minimum 3" in page and "Pas assez de tirs localisés" in page
    assert "n'invente ni tirs" in page
    for english in ("Known goals", "located shots", "Statistics by match", "Not enough located shots", "Upper Left"):
        assert english not in page

    team = N(team_type="national_team", age_group="U18", country="FRA", name="France", competition="C",
             season_label="2026", id=1)
    cov = text(env.get_template("evidence_coverage.html").render(
        totals=N(with_performance=1, teams=2, with_matches=1, documented_matches=3, performance_matches=1),
        rows=[{"team": team, "evidence_seasons": [], "coverage_score": 40, "state": "roster_only",
               "roster_players": 13, "documented_matches": 0, "evidence_players": 0, "performance_matches": 0,
               "performance_players": 0, "missing_player_evidence": 13}]))
    assert "Couverture des preuves" in cov and "équipe nationale" in cov and "effectif seulement" in cov
    assert "Evidence coverage" not in cov and "roster only" not in cov

    x = N(gender="Women", player_name="A B", to_team="X", from_team="Y", season="2026-2027", signal_type="rumour",
          published_date="2026-06-10", confidence_score=0.4, source_url="u", source_name="S",
          source_tier="media_direct_interview")
    mk = text(env.get_template("transfer_watch.html").render(
        transfers=[x], targets=[], profile_by_name={},
        sources=[N(name="n", platform="p", refresh_hours=6, trust_level="official", note="", url="u")]))
    assert "1 rumeur" in mk and "Rumeurs actives" in mk and "Féminin" in mk and "entretien média direct" in mk
    assert "Active rumours" not in mk and "Search profile" not in mk and "every 6h" not in mk


def test_historique_des_analyses_en_francais_p2_165():
    import re
    from datetime import datetime
    from pathlib import Path
    from types import SimpleNamespace as N

    import jinja2

    from services.rating_labels import install_rating_labels, run_status_label

    assert run_status_label("analysis_failed") == "échec de l'analyse" and run_status_label("x_y") == "x y"
    root = Path(__file__).resolve().parents[1]
    assert "samples ·" not in (root / "extensions.py").read_text(encoding="utf-8")
    env = jinja2.Environment(loader=jinja2.ChoiceLoader([
        jinja2.DictLoader({"base.html": "{% block content %}{% endblock %}"}),
        jinja2.FileSystemLoader(str(root / "templates")),
    ]))
    install_rating_labels(env)

    def text(html):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))

    match = N(id=3, match_date=None, competition=None, team=N(name="A"), opponent="B")
    run = {"kind": "vision", "created_at": datetime(2026, 12, 7, 2, 0), "status": "baseline_complete",
           "engine": "vision-v1", "detail": "12 images analysées"}
    page = text(env.get_template("analysis_history.html").render(
        rows=[{"match": match, "runs": [run], "events_count": 1, "media_count": 0}], total_runs=1, web_demo_mode=True))
    assert "1 passage enregistré" in page and "1 événement tagué" in page and "événement codé" not in page and "0 preuve" in page
    assert "pré-analyse terminée" in page and "vision-v1" in page and "Stockage de démonstration" in page
    for english in ("saved runs", "tagged events", "evidence items", "Open match", "baseline complete"):
        assert english not in page
    empty = text(env.get_template("analysis_history.html").render(rows=[], total_runs=0))
    assert "Aucune analyse de match enregistrée" in empty and "Analyser un match" in empty


def test_dossier_seance_video_analyse_approfondie_en_francais_p2_166():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "templates" / "match_intelligence.html").read_text(encoding="utf-8")
    for english in (">VIDEO SESSION PACK<", ">Prepare video pack<", ">WHAT TO WATCH<", ">CLASSIC RISK<",
                    ">COACHING QUESTION<", ">Open moment<", ">No clip yet<", "tagged passes", ">goals<", ">shots<",
                    "No phase sequences have been identified yet."):
        assert english not in text
    assert "DOSSIER DE SÉANCE VIDÉO" in text and "QUESTION DE COACHING" in text
    assert "'passes taguées' if (s.passes or 0) >= 2 else 'passe taguée'" in text
    # Clés de traduction conservées pour les autres langues.
    assert 'data-i18n="review.question"' in text and 'data-i18n="review.{{s.phase}}.watch"' in text


def test_profil_joueuse_unifie_en_francais_p2_167():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "templates" / "unified_player_profile.html").read_text(encoding="utf-8")
    visible = re.findall(r">([^<{]{3,})<", text)
    english = re.compile(r"\b(the|of|with|not|yet|is|are|evidence|player|shots?|goals?|matches|records)\b")
    assert [v for v in visible if english.search(v)] == []
    assert "dimension_label(name)" in text and "zone_label(target_pref.label)" in text
    assert "evidence_label(r.source_tier)" in text and "confidence_label_fr(r.confidence_label)" in text
    bio = (root / "services" / "player_biography.py").read_text(encoding="utf-8")
    assert "No earlier club has been verified" not in bio and "Aucun ancien club" in bio


def test_repertoire_et_equipe_de_france_en_francais_p2_168():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    english = re.compile(r"\b(the|of|with|not|is|are|evidence|player|players|matches|goals|metrics|names|game|Open|Search)\b")
    for name in ("player_intelligence.html", "france_intelligence.html"):
        text = (root / "templates" / name).read_text(encoding="utf-8")
        visible = [v for v in re.findall(r">([^<{]{3,})<", text) if "{%" not in v and "%}" not in v]
        assert [v for v in visible if english.search(v)] == [], name
    registry = (root / "templates" / "player_intelligence.html").read_text(encoding="utf-8")
    assert "evidence_label(p.roster_status)" in registry and "'Poste à confirmer'" in registry
    france = (root / "templates" / "france_intelligence.html").read_text(encoding="utf-8")
    assert "metric_label(metric)" in france and "role_label(row.profile.role)" in france


def test_calendrier_en_francais_p2_170():
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "templates" / "calendar.html").read_text(encoding="utf-8")
    visible = [v for v in re.findall(r">([^<{]{3,})<", text) if "{%" not in v]
    english = re.compile(r"\b(the|of|with|not|yet|is|are|Saved|Add|Calendar|Standings|records|Source)\b")
    assert [v for v in visible if english.search(v)] == []
    assert "st.label(m.status)" in text and "{% import '_match_status.html' as st %}" in text


def test_mon_equipe_en_francais_sans_bilan_invente_p2_171():
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "templates" / "my_team.html").read_text(encoding="utf-8")
    visible = [v for v in re.findall(r">([^<{]{3,})<", text) if "{%" not in v]
    english = re.compile(r"\b(the|of|with|not|is|are|Next|Open|View|Player|Training|matches|wins|HOME|AWAY)\b")
    assert [v for v in visible if english.search(v)] == []
    # Plus de bilan par défaut inventé (12 matchs, 166 buts…) quand la saison n'est pas enregistrée.
    for invented in ("else 12", "else 10", "else 166", "else 119"):
        assert invented not in text
    assert "Bilan détaillé indisponible" in text


def test_role_par_defaut_et_simulateur_en_francais():
    from pathlib import Path
    assert role_label("Role to confirm") == "Poste à confirmer"
    assert role_label("Senior international") == "Internationale senior"
    html = (Path(__file__).resolve().parents[1] / "templates" / "match_simulation.html").read_text(encoding="utf-8")
    assert "{{ role_label(p.role) }} · impact" in html


def test_template_counts_are_agreed_in_french_p3_28():
    """P3-28 : plus de « séquence(s) », « match(s) », « 1 buts » dans les pages joueuse / équipes / séance vidéo."""
    import pathlib
    import jinja2
    from services.rating_labels import install_rating_labels

    env = jinja2.Environment()
    install_rating_labels(env)
    assert env.from_string("{{nb(1, 'but', 'buts')}} / {{nb(2, 'match', 'matchs')}}").render() == "1 but / 2 matchs"
    assert env.from_string("{{nb(0, 'séquence', 'séquences')}}").render() == "0 séquence"
    root = pathlib.Path(__file__).resolve().parents[1]
    for name, banned in (("video_session_elite.html", "séquence(s)"),
                         ("prospect_detail.html", "match(s)"),
                         ("premium_national_teams.html", "match(s)"),
                         ("browser_capture_v4.html", "segment(s)"),
                         ("match_simulation.html", "absence(s)")):
        assert banned not in (root / "templates" / name).read_text(encoding="utf-8")
    for module in ("prospect_routes.py", "premium_national_routes.py", "video_session_routes.py"):
        assert "install_rating_labels(" in (root / module).read_text(encoding="utf-8")
    # ex-V5 fusionnée dans V7 (P3-1, passage 152)
    assert "segment(s)" not in (root / "capture_turbo_routes_v7.py").read_text(encoding="utf-8")


def test_coach_dossier_page_in_french():
    """Dossier entraîneur (/coach-intelligence/{id}) rendu en français, statuts et niveaux de source traduits."""
    import pathlib
    import jinja2
    from services.rating_labels import evidence_label, install_rating_labels

    root = pathlib.Path(__file__).resolve().parents[1]
    src = (root / "templates" / "coach_intelligence_detail.html").read_text(encoding="utf-8")
    for english in ("COACH DOSSIER", "Evidence status", "What is actually supported", "Source tier",
                    "performance not rated yet", "No evidence-supported", "Open source", ">Season<", ">Team<"):
        assert english not in src, english
    assert evidence_label("historical_confirmed") == "historique confirmé"
    assert evidence_label("club_official") == "club (officiel)"
    env = jinja2.Environment()
    install_rating_labels(env)
    body = src.split("{% block content %}", 1)[1].rsplit("{% endblock %}", 1)[0]

    class Coach:
        canonical_name, role, team_name, season = "X", "Entraîneur", "CNM", "2025-2026"
        biography = {"completeness": 40, "verified_fact_count": 1, "career": [], "honours": [], "research_gaps": []}
        confidence_score, evaluation_overall, status, source_tier = 0.9, None, "historical_confirmed", "club_official"
        source_url, tactical_identity, note = None, None, None

    html = env.from_string(body).render(coach=Coach, dimensions=[("Identité tactique", None)])
    assert "1 fait vérifié" in html and "historique confirmé" in html and "club (officiel)" in html
    assert "0 étape sourcée" in html and "performance pas encore évaluée" in html
    ext = (root / "extensions.py").read_text(encoding="utf-8")
    assert '"Tactical identity"' not in ext and '"Identité tactique"' in ext
