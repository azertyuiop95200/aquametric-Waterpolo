"""P3-2810 (lacune 720 (1)) : conclusion « … est plutôt à vérifier » dite une seule fois quand la ligne de la période (P3-2705)
la donne déjà pour la même raison (le codage) ; la ligne « Fin de P1 » garde le constat."""
from analytics.box_score import shorten_repeated_end_verdict

PERIOD = ("P1 : Granville 2 buts au tableau d'équipes de P1, 1 codé — le tableau de score lu par la vidéo en fin de P1 "
          "(1–1 à 89,8 s de la vidéo) compte 1 but de cette équipe jusqu'à P1, comme le codage : le tableau d'équipes est "
          "plutôt à vérifier (tableau de la période comparé aux buts codés de cette période)")
END = ("Fin de P1 : tableau d'équipes, score de P1 Granville 2 – 1 Lille, tableau de score lu à la fin de P1 (P1 0:00, 89,8 s "
       "de vidéo) Granville 1–1 Lille — le codage compte aussi Granville 1 – 1 Lille jusqu'à P1, comme le tableau lu : le "
       "tableau d'équipes est plutôt à vérifier (rien n'est corrigé).")


def test_end_line_refers_to_period_verdict():
    out = shorten_repeated_end_verdict([PERIOD], [END])
    assert out == [END.split(", comme le tableau lu : ")[0]
                   + ", comme le tableau lu (même conclusion que pour P1 ci-dessus ; rien n'est corrigé)."]
    assert sum(s.count("plutôt à vérifier") for s in [PERIOD] + out) == 1
    assert "Granville 1 – 1 Lille jusqu'à P1" in out[0]  # constat gardé


def test_unchanged_otherwise():
    assert shorten_repeated_end_verdict([], [END]) == [END]
    assert shorten_repeated_end_verdict([PERIOD.replace("P1 :", "P2 :", 1)], [END]) == [END]  # autre période
    feuille = PERIOD.replace("le tableau d'équipes est", "la feuille est")
    assert shorten_repeated_end_verdict([feuille], [END]) == [END]  # autre fichier mis en cause
    other = END.replace("le codage compte aussi", "la feuille par joueuse de P1 compte")
    assert shorten_repeated_end_verdict([PERIOD], [other]) == [other]  # autre raison
    f_end = END.replace("le tableau d'équipes est plutôt", "la feuille est plutôt")
    assert shorten_repeated_end_verdict([feuille], [f_end])[0].endswith("(même conclusion que pour P1 ci-dessus ; rien n'est corrigé).")
