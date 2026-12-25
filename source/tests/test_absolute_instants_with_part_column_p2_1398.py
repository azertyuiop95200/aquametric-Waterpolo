"""P2-1398 : colonne « partie » remplie mais instants comptés depuis le début de la vidéo ASSEMBLÉE (8:40 en partie 2
d'un match en 3 parties de 8 min) : la ligne était refusée « au-delà de la durée de la partie 2 » sans dire que l'instant
tombe justement dans la partie 2 s'il est absolu. Dit désormais ; la ligne reste refusée (rien n'est deviné)."""
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"


def _errors(csv_text):
    _, _, errors, _ = merge_csv_files([("j.csv", csv_text)], conflicts=[], part_offsets=[0, 480, 960], part_count=3,
                                      video_duration_s=1440)
    return errors


def test_absolute_instant_inside_its_part_is_explained():
    errors = _errors(H + "1,7:00,A,7,tir,but,30,1\n2,7:00,A,4,tir,but,520,2\n")
    assert len(errors) == 1
    assert "au-delà de la durée de la partie 2" in errors[0]
    assert "il tombe dans cette partie (8:00–16:00)" in errors[0] and "vider la colonne « partie »" in errors[0]


def test_instant_outside_its_part_keeps_the_plain_message():
    errors = _errors(H + "2,7:00,A,4,tir,but,1100,2\n")
    assert len(errors) == 1 and "au-delà de la durée de la partie 2" in errors[0]
    assert "vider la colonne" not in errors[0]
