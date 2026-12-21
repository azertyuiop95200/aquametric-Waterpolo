"""P1-285 : la ligne « Total » d'une feuille de totaux était ignorée sans contrôle. Une ligne de joueuse rejetée
(case illisible) ou absente rendait les totaux recalculés plus faibles que ceux de la feuille, sans le dire. L'écart
est maintenant signalé « à vérifier » (rien n'est corrigé : les totaux affichés restent ceux des lignes lues)."""
from analytics import box_score
from analytics.app_bridge import team_aliases

NAMES = {'A': 'Nice', 'B': 'Lille'}
SHEET = ("Equipe;Bonnet;Nom;Buts/Tirs;Excl;Arrêts\n"
         "Nice;1;Durand;0/0;0;8\nNice;4;Martin;3/5;1;\nNice;7;Leroy;2/6;2;\nNice;Total;;5/11;3;8\n"
         "Lille;1;Petit;0/0;0;6\nLille;5;Roux;4/9;3;\nLille;9;Blanc;1/2;E;\nLille;Total;;5/11;3;6\n")


def _parse(sheet):
    checks = []
    rows, errors = box_score.parse_files([('f.csv', sheet)], team_aliases('Nice', 'Lille'), total_checks=checks,
                                         names=NAMES)
    return rows, errors, checks


def test_rejected_player_line_shows_total_gap():
    rows, errors, checks = _parse(SHEET)
    assert len(errors) == 1 and 'Blanc' not in str(rows)
    assert len(checks) == 1, checks
    assert checks[0].startswith('f.csv — Lille : buts 5 sur la ligne Total, 4 dans les lignes lues, '
                                'tirs 11 sur la ligne Total, 9 dans les lignes lues')
    assert 'à vérifier' in checks[0]
    assert box_score.team_totals(rows)['B']['buts'] == 4  # rien n'est corrigé


def test_matching_totals_and_unknown_team_total_are_silent():
    ok = SHEET.replace("Lille;9;Blanc;1/2;E;\n", "Lille;9;Blanc;1/2;0;\n")
    assert _parse(ok)[2] == []
    # « Total » dans la colonne equipe : équipe inconnue, aucun contrôle deviné.
    assert _parse("equipe,joueur,buts\nA,4,2\nTotal,,5\n")[2] == []
    # Sans liste : comportement inchangé.
    assert box_score.parse_files([('f.csv', SHEET)], team_aliases('Nice', 'Lille'))[0]


def test_block_title_team_total_checked():
    sheet = "Nice\nBonnet;Nom;Buts\n4;Martin;2\nTotal;;3\nLille\nBonnet;Nom;Buts\n5;Roux;1\nTotal;;1\n"
    rows, errors, checks = _parse(sheet)
    assert rows and not errors, errors
    assert len(checks) == 1 and checks[0].startswith('f.csv — Nice : buts 3 sur la ligne Total, 2 dans les lignes lues')
