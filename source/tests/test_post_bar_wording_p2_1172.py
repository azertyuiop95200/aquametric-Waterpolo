"""P2-1172 : « Hit the bar », « Off the post », « Cross bar », « Upright », « Post out », « Poteau sortant » = tir sur le montant
sans but (poteau) ; « Goal off the post » / « In off the post » = but. Avant : « issue de tir inconnue », tir rejeté (réussite
au tir faussée). « Bar down » et « Frame » restent refusés (ambigus) ; sur une passe, ces mots ne sont jamais lus."""
import pytest

from analytics.app_bridge import merge_csv_files


def _issue(kind, outcome):
    csv = f"periode,chrono,equipe,joueur,type,issue\n1,5:00,A,5,{kind},{outcome}\n"
    _, parsed, errors, _ = merge_csv_files([("p.csv", csv)])
    return [r["issue"] for r in parsed], errors


@pytest.mark.parametrize("outcome", ["Hit the bar", "Hit the post", "Off the post", "Off the bar", "Cross bar", "Upright",
                                     "Post out", "Poteau sortant", "Touche le poteau", "Hit the crossbar"])
def test_post_or_bar_without_goal_is_poteau(outcome):
    assert _issue("Shot", outcome) == (["poteau"], [])


@pytest.mark.parametrize("outcome", ["Goal off the post", "In off the post", "Goal off the bar"])
def test_in_off_the_post_is_a_goal(outcome):
    assert _issue("Shot", outcome) == (["but"], [])


@pytest.mark.parametrize("outcome", ["Bar down", "Frame"])
def test_ambiguous_words_stay_rejected(outcome):
    issues, errors = _issue("Shot", outcome)
    assert issues == [] and "issue de tir inconnue" in errors[0]


def test_words_on_a_pass_are_not_read():
    issues, errors = _issue("Pass", "Off the post")
    assert issues == [] and errors
