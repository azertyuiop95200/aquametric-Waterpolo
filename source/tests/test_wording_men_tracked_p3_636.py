"""P3-636 : état du suivi vidéo d'un match masculin : « 11.3 joueurs suivies par image » (participe resté au féminin)."""
from analytics.wording import masculinize_text


def test_tracked_players_participle_is_masculine():
    assert masculinize_text("11.3 joueuses suivies par image en moyenne.") == "11.3 joueurs suivis par image en moyenne."
    assert masculinize_text("la joueuse suivie") == "le joueur suivi"
    # « suivie » sans nom accordé (partie de vidéo, équipe) reste au féminin
    assert masculinize_text("Partie 1 : suivie (0–20 s)") == "Partie 1 : suivie (0–20 s)"
