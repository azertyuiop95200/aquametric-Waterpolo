"""P2-2143 (sonde 654 `sonde_deux_fichiers.py --chevauchement --chevauchement-variante joueur --feuilles q12 --tableaux juste`) :
vidéo commencée à P1 3:00, durée de période non réglée : seul le déroulé du score disait « début de P1 peut-être non filmé » ;
l'en-tête de la page Statistiques, qui dit « Vidéo arrêtée à P1 0:20 … », taisait le début (alors qu'une durée réglée y donne
« Vidéo commencée à P1 3:00 … »). Dit maintenant, sans rien affirmer (« peut-être », « si les périodes durent 8:00 »)."""
import re

from analytics.cli import generate_report

CSV = "periode,chrono,equipe,joueur,type,issue\n1,2:00,A,4,tir,but\n1,1:00,B,9,tir,but\n"


def _header(meta):
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta)
    assert not errors
    m = re.search(r'<p class="sub warn" id="debutVideoSuppose"[^>]*>(.*?)</p>', html)
    return m.group(1).replace("&#x27;", "'").replace("&#39;", "'") if m else None


def test_maybe_start_said_in_header():
    sup = {"period": 1, "clock": 180, "second": 0.0, "missing_play_s": 300, "period_length_s": 480, "assumed": True}
    txt = _header({"debut_video_suppose": sup})
    assert txt == ("Vidéo commencée à P1 3:00 (première lecture du tableau) : début de P1 peut-être non filmé (5:00 de jeu si "
                   "les périodes durent 8:00), durée de période non réglée (la régler dans « Coder le match » pour le mesurer) ; "
                   "aucune action de ces moments n'est codée, mais le temps en tête et les périodes sans marquer les comptent "
                   "depuis le début de P1."), txt


def test_sure_start_bound_first():
    sup = {"period": 1, "clock": 90, "second": 0.0, "missing_play_s": 390, "period_length_s": 480, "assumed": True,
           "sure": True, "sure_missing_s": 90}
    txt = _header({"debut_video_suppose": sup})
    assert "début de P1 non filmé (au moins 1:30 de jeu, 6:30 si les périodes durent 8:00)" in txt, txt


def test_proved_start_or_link_unchanged():
    dv = {"period": 1, "clock": 180, "second": 0.0, "missing_play_s": 240, "period_length_s": 420}
    assert _header({"debut_video": dv}) is None
    sup = {"period": 1, "clock": 180, "second": 30.0, "missing_play_s": 300, "period_length_s": 480, "assumed": True,
           "hors_lien": True, "origin": 30.0, "first_clock": 180}
    # P3-2161 : lien YouTube : bandeau propre au lien (« Capture commencée au curseur … hors du lien »), pas « non filmé »
    txt = _header({"debut_video_suppose": sup})
    assert txt.startswith("Capture commencée au curseur du lien (0:30) : début de P1 peut-être hors du lien") and \
        "non filmé (" not in txt, txt
