"""P3-474 : scouting / simulation — joueuse « DUPONT Marie » (fiche) et « Marie Dupont » (statistiques de la
bibliothèque) rapprochées ; avant, la clé dépendait de l'ordre des mots (et retirait « wp » / « club » au milieu
d'un nom de personne)."""
from services.simulation import _player_key


def test_player_key_ignores_word_order_and_accents():
    assert _player_key("DUPONT Marie") == _player_key("Marie Dupont") == _player_key("Dupont, Marie")
    assert _player_key("Jelena Petrović") == _player_key("Petrovic Jelena")


def test_player_key_keeps_distinct_people_and_club_words():
    assert _player_key("Lea Dupont") != _player_key("Marie Dupont")
    assert _player_key("Dupont M.") != _player_key("Dupont Marie")
    assert _player_key("Clubine Wpalo") != _player_key("ine alo")
