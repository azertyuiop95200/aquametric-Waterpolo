"""P2-2702 (reste de P2-2681) : avis d'import du tableau d'équipes « écart pour l'équipe A (but manquant, en trop ou mal
attribué ?) » alors que le but manquant a été rejeté (chrono invalide) dans cet import ou à l'import précédent repris par
« Ajouter » : l'avis le dit quand les buts rejetés font exactement l'écart."""
import json
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

CONFLICT = ("equipes.xlsx : feuille de totaux par équipe (pas ajoutée aux actions : les totaux du rapport sont recalculés à "
            "partir des actions) — buts de la feuille A 3 – 1 B, buts codés A 2 – 1 B : écart pour l'équipe A (but manquant, "
            "en trop ou mal attribué ?) — à vérifier")
GOAL = {"error": "ligne 3 : chrono invalide (période de 7:00)", "periode": "2", "chrono": "7:20", "equipe": "A",
        "joueur": "9", "type": "tir", "issue": "but"}


def test_previous_import_rejected_goal_explains_gap(tmp_path, monkeypatch):
    match = SimpleNamespace(id=5, owner_id=1, team_id=2)
    log = tmp_path / "log.json"
    log.write_text(json.dumps({"owner_id": 1, "team_id": 2, "revision": 4, "summary": {"recode": [GOAL]}}), encoding="utf-8")
    monkeypatch.setattr(msr, "_import_log_path", lambda m: log)
    prev = msr._previous_recode(match, 4)
    assert prev == [GOAL] and msr._previous_recode(match, 5) == [] and msr._previous_recode(match, None) == []
    out = msr._team_sheet_conflicts_rejected([CONFLICT, "autre avis"], [], prev)
    assert out[1] == "autre avis"
    assert out[0].endswith("écart pour l'équipe A (but manquant, en trop ou mal attribué ?) — 1 but de l'équipe A rejeté à "
                           "l'import précédent, non compté (à recoder) : il explique cet écart — à vérifier")
    named = msr._overlap_team_names(out, ("Granville", "Lille"))[0]
    assert "1 but de Granville rejeté à l'import précédent" in named


def test_current_import_and_same_action_counted_once():
    out = msr._team_sheet_conflicts_rejected([CONFLICT], [GOAL], [dict(GOAL, error="import précédent : …")])
    assert "1 but de l'équipe A rejeté dans cet import, non compté (à recoder) : il explique cet écart" in out[0]


def test_nothing_when_counts_differ_or_team_unknown():
    other = dict(GOAL, equipe="B")
    assert msr._team_sheet_conflicts_rejected([CONFLICT], [GOAL, other], []) == [CONFLICT]
    assert msr._team_sheet_conflicts_rejected([CONFLICT], [dict(GOAL, equipe="")], []) == [CONFLICT]
    assert msr._team_sheet_conflicts_rejected([CONFLICT], [dict(GOAL, issue="rate")], []) == [CONFLICT]
    assert msr._team_sheet_conflicts_rejected([CONFLICT], [], []) == [CONFLICT]


def test_rejected_goal_explains_one_team_only_p3_2741():
    """P3-2741 : buts rejetés = écart d'une seule équipe (l'autre garde un écart sans but rejeté) : dit pour cette équipe."""
    conflict = CONFLICT.replace("buts codés A 2 – 1 B", "buts codés A 2 – 0 B").replace(
        "(but manquant, en trop ou mal attribué ?)", "(but manquant, en trop ou mal attribué ?) ; équipe B : 1 but à la "
        "feuille, aucune action comptée au codage (codage d'une seule équipe, ou ses actions rejetées) : non comparée")
    out = msr._team_sheet_conflicts_rejected([conflict], [dict(GOAL, equipe="B")], [])
    assert out[0].endswith("non comparée — 1 but de l'équipe B rejeté dans cet import, non compté (à recoder) : il explique "
                           "l'écart de cette équipe (seulement) — à vérifier")
    assert "— 1 but de Lille rejeté dans cet import" in msr._overlap_team_names(out, ("Granville", "Lille"))[0]
    # deux buts rejetés de B pour un écart de 1 : rien
    two = [dict(GOAL, equipe="B"), dict(GOAL, equipe="B", chrono="6:00")]
    assert msr._team_sheet_conflicts_rejected([conflict], two, []) == [conflict]
