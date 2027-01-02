"""P2-2853 : feuille par joueuse partielle (feuilles de période reçues, en attente) : les périodes entières du tableau d'équipes
couvertes par les feuilles reçues y sont comparées, au lieu de « non comparée » seulement."""
import match_stats_routes as msr

PARTIAL = "la feuille par joueuse ne couvre qu'une partie du match"


def _run(monkeypatch, pend, sheet):
    monkeypatch.setattr(msr, "_box_partial_scope", lambda db, match: PARTIAL)
    monkeypatch.setattr(msr, "_pending_period_goals", lambda db, match: pend)
    return msr._box_partial_with_pending(None, None, sheet, ("Granville", "Lille"))


def test_half_gap(monkeypatch):
    out = _run(monkeypatch, {1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}},
               {"mi_temps": {"1": {"A": 2, "B": 1}, "2": {"A": 0, "B": 0}}})
    assert out == (PARTIAL + " ; feuilles reçues comparées au tableau en MT1 : feuilles Granville 1 – 1 Lille, "
                   "tableau d'équipes 2 – 1 (écart pour Granville)")


def test_quarters_same_and_mixed(monkeypatch):
    sheet = {"periodes": {"1": {"A": 1, "B": 0}, "2": {"A": 1, "B": 1}, "3": {"A": 0, "B": 0}, "4": {"A": 0, "B": 0}}}
    assert _run(monkeypatch, {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}, sheet).endswith(
        " ; feuilles reçues comparées au tableau en P1, P2 : mêmes buts")
    out = _run(monkeypatch, {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}}, sheet)
    assert out.endswith(" ; feuilles reçues comparées au tableau en P2 : feuilles Granville 1 – 0 Lille, tableau d'équipes "
                        "1 – 1 (écart pour Lille), mêmes buts en P1")


def test_nothing_comparable(monkeypatch):
    # MT1 à moitié couverte (P1 seule) ou pas de feuilles en attente : inchangé
    assert _run(monkeypatch, {1: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}},
                {"mi_temps": {"1": {"A": 2, "B": 1}, "2": {"A": 0, "B": 0}}}) == PARTIAL
    assert _run(monkeypatch, None, {"periodes": {"1": {"A": 1, "B": 0}}}) == PARTIAL
    monkeypatch.setattr(msr, "_box_partial_scope", lambda db, match: "")
    assert msr._box_partial_with_pending(None, None, {"periodes": {}}, ("G", "L")) == ""
