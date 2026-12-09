"""P2-206 : la chronologie unifiée affichait les types internes (« unclassified_action_candidate », « goal »)."""
from services.unified_timeline import review_candidates, unified_timeline


def test_internal_types_get_french_labels_and_raw_value_is_kept():
    out = unified_timeline(
        coded=[dict(periode=1, chrono="07:00", equipe="A", type="tir", issue="but", video_s=5)],
        verified=[dict(second=40.0, event_type="goal", perspective="for")],
        candidates=[dict(second=2, event_type="unclassified_action_candidate", confidence_label="LOW")],
        video_actions=[dict(second=9, label="Passe réussie", side="for", confidence=0.9)])
    by_raw = {r["action"]: r["action_label"] for r in out["rows"]}
    assert by_raw["unclassified_action_candidate"] == "Action non classée candidate (à vérifier)"
    assert by_raw["goal"] == "But"
    assert by_raw["tir"] == "Tir"
    assert by_raw["Passe réussie"] == "Passe réussie"
    assert all("_" not in r["action_label"] for r in out["rows"])


def test_review_rows_carry_the_label():
    tl = unified_timeline(candidates=[dict(second=3, event_type="unclassified_action_candidate")])
    row = review_candidates(tl)["rows"][0]
    assert row["action"] == "unclassified_action_candidate" and "_" not in row["action_label"]


def test_result_page_shows_label_not_internal_code():
    import pathlib
    for name in ("analysis_result_clean_v2.html", "analysis_report_portable.html", "match_coding.html"):
        text = (pathlib.Path(__file__).resolve().parents[1] / "templates" / name).read_text(encoding="utf-8")
        assert "action_label" in text, name


def test_coded_timeline_labels_from_coding_summary():
    from analytics.app_bridge import coding_summary
    csv_text = ("periode,chrono,equipe,joueur,type,issue,situation\n1,07:00,A,4,tir,arret,\n"
                "1,06:00,B,7,tir,hors_cadre,superiorite\n2,05:00,A,,temps_mort,,\n")
    s = coding_summary(csv_text, names={"A": "Nous", "B": "Eux"})
    rows = s["timeline"]
    shot = next(r for r in rows if r["issue"] == "arret")
    assert (shot["type_label"], shot["issue_label"], shot["situation_label"]) == ("Tir", "Arrêt", "Jeu placé (6c6)")
    off = next(r for r in rows if r["issue"] == "hors_cadre")
    assert off["issue_label"] == "Hors cadre" and off["situation_label"] == "Supériorité (6c5)"
    assert off["type"] == "tir" and off["issue"] == "hors_cadre"  # valeurs d'origine conservées
    assert any(r["type_label"] == "Temps mort" for r in rows)
    ut = unified_timeline(coded=rows, names={"A": "Nous", "B": "Eux"})
    labels = {r["action_label"] for r in ut["rows"]}
    assert "Temps mort" in labels and all("_" not in r["detail"] for r in ut["rows"])
    assert any(r["detail"] == "Hors cadre · Supériorité (6c5)" for r in ut["rows"])
