"""Accords en nombre des messages (agent P3-24 / P3-25) : 0 et 1 au singulier, jamais « (s) »."""
from analytics.app_bridge import _apply_part_offset
from services.accords import nb, pl


def test_pl_and_nb_follow_french_rule():
    assert pl(0, 'partie', 'parties') == 'partie' and pl(1, 'partie', 'parties') == 'partie'
    assert pl(2, 'partie', 'parties') == 'parties' and pl(1.5, 'a', 'b') == 'a'
    assert nb(3, 'doublon ignoré', 'doublons ignorés') == '3 doublons ignorés'
    assert nb(1, 'fichier', 'fichiers') == '1 fichier'
    assert pl(None, 'a', 'b') == 'b'                       # nombre inconnu : forme générale, pas d'erreur


def test_unknown_part_message_is_agreed():
    one = _apply_part_offset({'_partie': '3'}, [])
    assert 'le match a 1 partie vidéo calée' in one and '(s)' not in one
    two = _apply_part_offset({'_partie': '3'}, [0.0, 600.0])
    assert 'le match a 2 parties vidéo calées' in two and '(s)' not in two
