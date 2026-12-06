"""P2-120 : part des buts avec passe décisive codée ; but sans passeuse = « indiscernable », pas un fait."""
import re

from analytics.cli import generate_report

HEAD = "periode,chrono,equipe,joueur,type,issue,situation,joueur2\n"


def _note(html):
    m = re.search(r'<p class="sub" id="couverturePassesDec">(.*?)</p>', html)
    return m.group(1) if m else None


def test_goals_without_passer_are_flagged_as_undecidable():
    html, errors = generate_report(HEAD + "1,7:00,A,4,tir,but,,5\n1,6:00,A,6,tir,but,,\n1,5:00,A,7,tir,but,penalty,\n"
                                   "1,4:00,B,3,tir,but,,2\n")
    assert errors == []
    note = _note(html)
    assert note is not None
    assert "1 but(s) sur 2 avec passe décisive codée ; 1 sans passeuse" in note and "indiscernable" in note
    assert "1 but(s) sur 1 avec passe décisive codée" in note and note.count("sans passeuse") == 1


def test_no_note_when_assists_are_not_coded():
    html, errors = generate_report(HEAD + "1,7:00,A,4,tir,but,,\n1,6:00,B,6,tir,but,,\n")
    assert errors == [] and _note(html) is None
