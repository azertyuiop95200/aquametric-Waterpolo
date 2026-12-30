"""P3-2170 (sonde 657 : `sonde_deux_fichiers.py --duree 7:00 --q2-start 300 --chevauchement --chevauchement-variante joueur
--feuilles ecart`) : le but du passage filmé deux fois est codé dans les deux fichiers avec une joueuse différente (P1 1:45,
Granville #4 et #7). Le contrôle de cohérence disait « 2 buts codés au même instant — doublon probable », mais le déroulé du
score affirmait « plus grand écart : +2 pour Granville », « plus longue série : Granville 2 » et la liste des buts affichait
2–0 sans réserve."""
from analytics.cli import generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n1,1:45,A,4,tir,but\n1,1:45,A,7,tir,but\n1,1:00,B,9,tir,but\n")


def test_duplicate_goal_flagged_in_score_flow_and_goal_list():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"))
    assert not errors
    assert "2 buts codés au même instant (P1 01:45) — doublon probable" in html  # contrôle de cohérence existant
    assert ('<span id="butsDoublons">à vérifier : 2 buts de Granville codés au même instant (P1 1:45) — doublon '
            'probable, compté tel quel dans les écarts, les séries et le temps en tête</span>') in html
    assert html.count('class="sub butDoublon"') == 1  # seul le 2ᵉ but du doublon est marqué
    assert "même équipe et même chrono qu'un but codé au-dessus : doublon probable, à vérifier" in html


def test_distinct_goals_unchanged():
    csv = "periode,chrono,equipe,joueur,type,issue\n1,1:45,A,4,tir,but\n1,1:30,A,7,tir,but\n1,1:00,B,9,tir,but\n"
    html, _ = generate_report(csv, team_names=("Granville", "Lille"))
    assert "butsDoublons" not in html and "butDoublon" not in html
