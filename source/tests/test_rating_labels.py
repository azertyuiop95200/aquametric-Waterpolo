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
