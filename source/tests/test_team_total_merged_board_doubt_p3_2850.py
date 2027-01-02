"""P3-2850 : en-tête « Score final » — le tableau d'équipes n'est plus cité deux fois de suite (parenthèse « compte comme le
tableau lu » puis réserve « le tableau d'équipes importé dit 1 – 1 ») : son total passe dans la parenthèse."""
from match_stats_routes import _merge_team_total_into_board_doubt, _one_check_word

BOARD = (" ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2"
         " (le tableau d'équipes compte comme le tableau lu : feuille plutôt en cause)")
TEAM = " ; à vérifier : le tableau d'équipes importé dit 1 – 1"


def test_team_total_placed_in_parenthesis_once():
    out = _one_check_word(_merge_team_total_into_board_doubt(BOARD, TEAM)
                          + " ; à vérifier : écart avec le score codé (1 – 1) non expliqué")
    assert out == (" ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2"
                   " (le tableau d'équipes importé, 1 – 1 au total, compte comme le tableau lu : feuille plutôt en cause)"
                   " ; écart avec le score codé (1 – 1) non expliqué")
    assert out.count("tableau d'équipes") == 1


def test_other_cases_unchanged():
    plain = " ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo en fin de P2"
    assert _merge_team_total_into_board_doubt(plain, TEAM) == plain + TEAM
    assert _merge_team_total_into_board_doubt(BOARD, "") == BOARD
    both = " ; à vérifier : le tableau d'équipes importé seul dit 1 – 1, la feuille par joueuse seule 2 – 1"
    assert _merge_team_total_into_board_doubt(BOARD, both) == BOARD + both
    assert _merge_team_total_into_board_doubt("", "") == ""
