"""P2-192 : pourcentages du rapport statistique arrondis moitié vers le haut (1/8 = 12,5 % -> 13 %), pas au pair."""
from analytics import report
from analytics.cli import generate_report


def test_r0_half_up():
    assert [report.r0(v) for v in (12.5, 37.5, 62.5, 87.5, 0.5, 2.5, 99.5)] == [13, 38, 63, 88, 1, 3, 100]
    assert report.r0(12.49) == 12 and report.r0(100 * 1 / 3) == 33 and report.r0(0) == 0
    assert report.p0(None) == '–' and report.p0(100 * 1 / 8) == '13 %'


def test_report_shot_success_one_of_eight():
    rows = ["periode,chrono,equipe,joueur,type,issue,situation"]
    rows += [f"1,{7 - k}:00,A,{k + 2},tir,{'but' if k == 0 else 'arret'},jeu_place" for k in range(8)]
    rows += ["1,0:30,B,4,tir,but,jeu_place"]
    html, errors = generate_report("\n".join(rows), team_names=("Granville", "Nantes"))
    assert not errors
    # Réussite au tir de Granville : 1/8 = 12,5 % -> 13 % (avant : 12 %).
    assert "13 %" in html and "12 %" not in html
