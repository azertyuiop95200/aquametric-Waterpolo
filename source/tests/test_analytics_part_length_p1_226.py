"""P1-226 : video_s relatif plus long que sa partie vidéo -> ligne rejetée (pas de glissement dans la partie suivante)."""
from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"


def test_relative_instant_longer_than_its_part_is_rejected():
    text = HEAD + "1,7:00,A,4,tir,but,700,1\n1,6:00,A,5,tir,but,30,1\n"
    _, parsed, errors, _ = merge_csv_files([("p.csv", text)], part_offsets=[0.0, 600.0])
    assert len(parsed) == 1
    assert any("partie 1" in e and "10:00" in e and "à vérifier" in e for e in errors)


def test_last_part_and_tolerance_are_not_rejected_here():
    text = HEAD + "1,7:00,A,4,tir,but,601,1\n2,7:00,A,4,tir,but,5000,2\n"
    out, parsed, errors, _ = merge_csv_files([("p.csv", text)], part_offsets=[0.0, 600.0])
    assert len(parsed) == 2 and not errors
    assert "5600" in out  # dernière partie : durée inconnue ici, décalage appliqué
