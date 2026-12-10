"""P1-330 : ligne « passe décisive » codée à l'instant de la passe, 1 à 3 s de chrono avant le but : avant, rejetée
(« sans but au même instant »). Rattachée au seul but de l'équipe qui suit dans les 3 s, rattachement signalé ; jamais
quand deux buts sont possibles, au-delà de 3 s, ou pour un but sur penalty."""
from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _run(body):
    conflicts = []
    merged, _, errors, _ = merge_csv_files([("m.csv", HEAD + body)], conflicts=conflicts)
    events, _ = load_events(merged)
    return events, errors, conflicts


def test_assist_one_second_before_goal_is_attached_and_flagged():
    events, errors, conflicts = _run("2,3:00,A,7,passe_decisive,,\n2,2:59,A,11,tir,but,\n")
    assert not errors
    assert [(e["type"], e["joueur"], e["joueur2"]) for e in events] == [("tir", "11", "7")]
    assert any("rattachée à ce but" in c and "1 s" in c for c in conflicts)


def test_same_instant_still_attached_without_notice():
    events, errors, conflicts = _run("1,5:00,A,7,passe_decisive,,\n1,5:00,A,11,tir,but,\n")
    assert not errors and events[0]["joueur2"] == "7"
    assert not any("rattachée" in c for c in conflicts)


def test_too_far_penalty_or_after_goal_is_rejected():
    for body in ("1,5:00,A,7,passe_decisive,,\n1,4:55,A,11,tir,but,\n",       # 5 s : trop loin
                 "1,5:00,A,7,passe_decisive,,\n1,4:58,A,11,tir,but,penalty\n",  # penalty : pas de passe décisive
                 "1,5:00,A,7,passe_decisive,,\n1,5:02,A,11,tir,but,\n",       # passe APRÈS le but
                 "1,5:00,A,7,passe_decisive,,\n1,4:58,B,11,tir,but,\n"):      # but de l'autre équipe
        events, errors, _ = _run(body)
        assert errors, body
        assert all(not e["joueur2"] for e in events if e["type"] == "tir"), body
