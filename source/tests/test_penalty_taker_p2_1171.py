"""P2-1171 : tireuse du penalty rangée dans une colonne « Penalty taker » / « Taker » / « Tireuse penalty » ou un objet JSON
« penalty: {taker: 5} » : avant, colonne listée non lue (but de penalty sans tireuse). Lue seulement sur un tir de penalty ;
sur un penalty concédé / obtenu (tireuse de l'autre équipe) : listée non lue ; différente de la joueuse : ligne rejetée."""
import json

from analytics.app_bridge import merge_csv_files

ALIASES = {"lyon": "A", "nice": "B"}


def _run(name, content):
    conflicts = []
    text, parsed, errors, _ = merge_csv_files([(name, content)], conflicts=conflicts, aliases=ALIASES)
    return parsed, errors, conflicts


def test_json_penalty_object_taker_is_the_shooter():
    data = [{"period": 1, "clock": "5:00", "team": "Lyon", "event": "Penalty", "result": "Goal", "penalty": {"taker": 5}},
            {"period": 1, "clock": "4:00", "team": "Nice", "event": "Penalty", "result": "Saved",
             "penalty": {"taker": {"number": 8}}}]
    parsed, errors, conflicts = _run("a.json", json.dumps(data))
    assert not errors
    assert [(r["equipe"], r["joueur"], r["type"], r["issue"], r["situation"]) for r in parsed] == [
        ("A", "5", "tir", "but", "penalty"), ("B", "8", "tir", "arret", "penalty")]
    assert not any("taker" in c for c in conflicts)


def test_csv_taker_columns_fill_or_agree():
    for header in ("Penalty taker", "Taker", "Tireuse penalty", "Penalty shooter #"):
        csv = (f"periode,chrono,equipe,joueur,type,issue,{header}\n1,5:00,Lyon,,penalty,but,5\n"
               f"1,4:00,Lyon,4,penalty,arret,#4\n")
        parsed, errors, conflicts = _run("b.csv", csv)
        assert not errors, header
        assert [r["joueur"] for r in parsed] == ["5", "4"], header
        assert not any(header.lower() in c.lower() for c in conflicts), header


def test_different_taker_rejects_the_row():
    csv = "periode,chrono,equipe,joueur,type,issue,Penalty taker\n1,3:00,Lyon,4,penalty,arret,6\n"
    parsed, errors, _ = _run("c.csv", csv)
    assert not parsed
    assert "qui a tiré le penalty ?" in errors[0] and "« 6 »" in errors[0]


def test_taker_on_conceded_penalty_or_plain_shot_stays_unread():
    data = [{"period": 1, "clock": "4:00", "team": "Lyon", "event": "Penalty conceded", "player": 7, "penalty": {"taker": 9}}]
    parsed, errors, conflicts = _run("d.json", json.dumps(data))
    assert [(r["joueur"], r["type"]) for r in parsed] == [("7", "penalty_concede")]
    assert any("penalty taker" in c for c in conflicts)
    csv = "periode,chrono,equipe,type,issue,situation,Taker\n1,2:00,Lyon,tir,but,penalty,5\n"
    parsed, errors, conflicts = _run("e.csv", csv)
    assert [r["joueur"] for r in parsed] == [""]   # non lue : la colonne est listée, rien n'est inventé
    assert any("Taker" in c for c in conflicts)


def test_flag_values_are_never_a_taker():
    csv = "periode,chrono,equipe,joueur,type,issue,Penalty taker\n1,5:00,Lyon,,penalty,but,oui\n"
    parsed, errors, _ = _run("f.csv", csv)
    assert [r["joueur"] for r in parsed] == [""]
