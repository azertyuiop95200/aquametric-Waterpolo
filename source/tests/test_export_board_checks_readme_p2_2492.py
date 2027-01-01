"""P2-2492 (sonde 689) : match codé avec tableau lu par la vidéo : contrôles du chrono codé et des buts codés (en tête de
rapport_statistique.html, P1-64 / P2-1385) absents du README de 07_statistiques du dossier .zip."""


def test_controles_chrono_et_buts_codes_dits_p2_2492():
    """P2-2492 : contrôles du chrono codé / des buts codés avec le tableau lu (en tête du rapport) repris dans le README."""
    from match_stats_routes import _report_board_checks_notes
    assert _report_board_checks_notes("") == []
    report = ('<div class="sub warn" id="clockBoardCheck" style="x">Contrôle du chrono codé avec le tableau lu par la vidéo :'
              '<ul style="m"><li>P1 05:00 codé, tableau P1 04:20 à 120 s.</li><li>P2 &amp; co.</li></ul></div>'
              '<div class="sub warn" id="goalBoardCheck" style="x">Contrôle des buts codés :<ul style="m">'
              '<li>But de Rouen à P1 05:00 : le score lu ne change pas.</li></ul></div>')
    notes = _report_board_checks_notes(report)
    assert notes[0] == ("Chrono codé comparé au tableau lu par l’analyse vidéo : 2 points à vérifier (dits en tête de "
                        "rapport_statistique.html, rien n’est corrigé) : P1 05:00 codé, tableau P1 04:20 à 120 s ; P2 & co.")
    assert notes[1].startswith("Buts codés comparés au score lu au tableau par l’analyse vidéo : 1 point à vérifier")
    assert notes[1].endswith(": But de Rouen à P1 05:00 : le score lu ne change pas.")
