"""P2-373 : « Blocked by 7 » / « Contré par le 4 » = tir contré, bonnet adverse gardé dans la note (jamais attribué).
P2-374 : « But (lob) » / « Saved - backhand » = issue + technique dans la note. P2-375 : poste codé comme type
(« Tir de l'aile », « Tir pointe », « Tir de loin », « Tir à 2 m ») = tir + zone déclarée, comptée dans le rapport."""
from analytics import app_bridge, events
from analytics.cli import generate_report

HEAD = "Période,Chrono,Équipe,Bonnet,Action,Résultat,Situation\n"


def _merge(text):
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return rows, errors


def _read(*lines):
    rows, errors = _merge(HEAD + "\n".join(lines) + "\n")
    return [(r["type"], r["issue"], r.get("note", ""), r.get("zone", "")) for r in rows], errors


def test_blocked_by_cap_reads_blocked_shot_and_keeps_cap_in_note():
    rows, errors = _read("1,7:00,A,11,Tir,Blocked by 7,", "1,6:00,A,11,Tir,Bloqué par le n°4,",
                         "1,5:00,B,3,Shot,Blocked (7),", "1,4:00,A,9,Tir,Contré par le 12,")
    assert errors == []
    assert [r[:2] for r in rows] == [("tir", "contre")] * 4
    assert [r[2] for r in rows] == ["contré par le bonnet 7 adverse", "contré par le bonnet 4 adverse",
                                    "contré par le bonnet 7 adverse", "contré par le bonnet 12 adverse"]


def test_blocked_by_goalkeeper_or_bad_cap_still_rejected():
    for issue in ("Blocked by GK 1", "Blocked by 123", "Bloqué par"):
        rows, errors = _read(f"1,7:00,A,11,Tir,{issue},")
        assert rows == [] and len(errors) == 1, issue


def test_issue_with_technique_in_brackets():
    rows, errors = _read("1,7:00,A,11,Tir,But (lob),", "1,6:00,A,11,Tir,Saved - backhand,",
                         "1,5:00,A,11,Tir,Goal (skip shot),")
    assert errors == []
    assert rows == [("tir", "but", "lob", ""), ("tir", "arret", "revers", ""), ("tir", "but", "tir à rebond", "")]


def test_issue_with_unknown_or_ambiguous_word_still_rejected():
    for issue in ("But - skip", "Raté (lob)", "Sauvé (lob)"):
        rows, errors = _read(f"1,7:00,A,11,Tir,{issue},")
        assert rows == [] and len(errors) == 1, issue


def test_shot_position_types_fill_declared_zone():
    rows, errors = _read("1,7:00,A,11,Tir de l'aile,But,", "1,6:00,A,11,Tir pointe,Arrêt,",
                         "1,5:00,A,11,Tir de loin,Hors cadre,", "1,4:00,B,4,Wing shot,Goal,",
                         "1,3:00,A,2,Tir à 2 m,But,")
    assert errors == []
    assert rows == [("tir", "but", "", "aile"), ("tir", "arret", "", "pointe"), ("tir", "hors_cadre", "", "extérieur"),
                    ("tir", "but", "", "aile"), ("tir", "but", "", "2 m")]


def test_shot_position_without_issue_or_contradicting_zone_rejected():
    rows, errors = _read("1,7:00,A,11,Tir de l'aile,,")
    assert rows == [] and "tir (aile) sans issue" in errors[0]
    rows, errors = _merge("Période,Chrono,Équipe,Bonnet,Action,Résultat,Zone\n1,7:00,A,11,Tir pointe,But,Aile gauche\n"
                          "1,6:00,A,11,Tir pointe,But,Pointe\n")
    assert len(rows) == 1 and rows[0]["zone"] == "Pointe"
    assert len(errors) == 1 and "contredit la zone « Aile gauche »" in errors[0]


def test_position_shots_counted_in_report_zone_table():
    merged, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", (
        HEAD + "1,7:00,A,11,Tir de l'aile,But,\n1,6:00,A,11,Tir de l'aile,Arrêt,\n1,5:00,A,7,Tir,But,\n"
        "1,4:00,B,3,Tir pointe,But,\n").encode())])
    assert errors == []
    stats = events.compute(rows)
    assert stats["equipes"]["A"]["buts"] == 2 and stats["equipes"]["B"]["buts"] == 1
    html, _ = generate_report(merged)
    table = html[html.index('class="coded-zones"'):]
    assert "<td>aile</td><td>1/2</td>" in table[:table.index("</table>")]
    assert "2 tirs sur 3 hors penalty ; les autres sans zone" in html
