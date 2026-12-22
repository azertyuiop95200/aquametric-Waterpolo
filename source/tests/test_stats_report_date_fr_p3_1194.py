"""P3-1194 : en-tête du rapport statistique : date ISO « 2026-11-14 » alors que les autres pages écrivent « 14/11/2026 »."""
from analytics.report import _date_fr


def test_iso_date_in_french():
    assert _date_fr("2026-11-14") == "14/11/2026"
    assert _date_fr("J3") == "J3" and _date_fr("") == "" and _date_fr(None) == ""
    assert _date_fr("14/11/2026") == "14/11/2026"


def test_header_uses_french_date():
    from analytics.cli import generate_report
    csv = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n"
    html, _ = generate_report(csv, team_names=("Lyon", "Nice"), meta={"date": "2026-11-14"})
    head = html[html.index("<header>"):html.index("</header>")]
    assert "14/11/2026" in head and "2026-11-14" not in head
