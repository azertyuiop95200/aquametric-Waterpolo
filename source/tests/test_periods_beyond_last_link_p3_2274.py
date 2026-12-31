"""P3-2274 (lacune 667, sonde P3-2271) : dernière vidéo du match recapturée courte, période en cours dont le chrono
restant dépasse le temps de lien non capturé : les périodes suivantes ne sont dans aucun lien. La page Statistiques les
disait « pas encore mesurées … à coder une fois capturées »."""
from analytics.box_score import _beyond_last_link

CS = {"last_part": True, "to_s": 210.0, "txt": "partie 2 du lien capturée seulement sur 0:28 (durée de la partie : 1:30)"}


def test_au_dela_de_la_derniere_video():
    assert _beyond_last_link({"period": 2, "clock": 62, "second": 147.8, "later_periods": [3, 4], "capture_short": CS})


def test_periode_qui_peut_finir_dans_le_lien_ou_autre_partie():
    end = {"period": 2, "clock": 20, "second": 147.8, "later_periods": [3, 4], "capture_short": CS}
    assert not _beyond_last_link(end)                                    # 20 s de chrono, 62 s de lien non capturé
    assert not _beyond_last_link(dict(end, clock=62, capture_short=dict(CS, last_part=False)))
    assert not _beyond_last_link({"period": 2, "clock": 62, "second": 147.8, "later_periods": [3, 4]})
