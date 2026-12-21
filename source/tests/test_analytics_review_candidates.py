"""P2-30 : candidats à vérifier proposés dans la page de codage (indices seulement, jamais d'événement)."""
from services.unified_timeline import review_candidates, unified_timeline


def test_only_timed_candidates_with_safe_hints():
    tl = unified_timeline(
        coded=[{"periode": 1, "chrono": "7:00", "equipe": "A", "type": "tir", "issue": "but", "video_s": 30}],
        video_actions=[{"second": 12.0, "label": "Tir", "side": "for", "identity": "7", "confidence": 0.8},
                       {"second": 50.0, "label": "Passe", "side": "unknown", "identity": "joueuse 4"}],
        auto_actions=[{"second": 40.0, "action": "but", "team": "Lille", "who": "#11"},
                      {"second": None, "action": "faute", "team": "Granville", "who": "3"},
                      {"second": 45.0, "action": "tir", "team": "Blancs", "who": "120"}],
    )
    out = review_candidates(tl, "Granville", "Lille")
    assert out["total"] == 4 and not out["truncated"]  # codé et non aligné exclus
    by_t = {r["second"]: r for r in out["rows"]}
    assert (by_t[12.0]["side"], by_t[12.0]["cap"]) == ("A", "7")
    assert (by_t[40.0]["side"], by_t[40.0]["cap"]) == ("B", "11")
    assert (by_t[45.0]["side"], by_t[45.0]["cap"]) == ("", "")      # nom inconnu, bonnet hors plage
    assert (by_t[50.0]["side"], by_t[50.0]["cap"]) == ("", "")      # équipe non déterminée, identité non numérique
    assert [r["second"] for r in out["rows"]] == sorted(by_t)


def test_same_team_names_give_no_side_and_truncation():
    tl = unified_timeline(auto_actions=[{"second": float(i), "action": "passe", "team": "X", "who": ""}
                                        for i in range(5)])
    out = review_candidates(tl, "X", "X", max_rows=3)
    assert out["total"] == 5 and out["truncated"] and len(out["rows"]) == 3
    assert all(r["side"] == "" for r in out["rows"])
    assert review_candidates(None)["rows"] == []
