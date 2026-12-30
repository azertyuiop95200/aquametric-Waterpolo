"""P3-2043 (sonde 644, lien YouTube en 2 parties capturées) : la page résultat affichait « Partie 1 : Les zones du tableau
d'affichage ne sont que des candidates ; aucune lecture du score ou du chrono n'est faite à ce stade » à côté de 18 lectures
du tableau : la correction P1-337 ne reconnaissait pas la limite préfixée « Partie k : » des parties agrégées."""
from services.analysis_product import SCOREBOARD_NOT_READ_NOTE, SCOREBOARD_READ_NOTE, _scoreboard_read_note


def test_prefixed_part_note_replaced():
    assert _scoreboard_read_note("Partie 2 : " + SCOREBOARD_NOT_READ_NOTE) == "Partie 2 : " + SCOREBOARD_READ_NOTE
    assert _scoreboard_read_note(SCOREBOARD_NOT_READ_NOTE) == SCOREBOARD_READ_NOTE


def test_other_notes_unchanged():
    assert _scoreboard_read_note("Partie 1 : Autre limite.") == "Partie 1 : Autre limite."
    assert _scoreboard_read_note({"partie": 1}) == {"partie": 1}
