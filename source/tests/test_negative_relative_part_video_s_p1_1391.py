"""P1-1391 : instant vidéo NÉGATIF relatif à sa partie (« -10 » en partie 2) : le décalage de la partie le rendait
positif (80 s pour une partie 2 commençant à 90 s) et l'action tombait à la fin de la partie 1 (lien vidéo, tableau lu
et contrôles de cohérence au mauvais endroit). Constaté dans la sonde du passage 518. Ligne refusée, jamais devinée."""
from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue,video_s,partie\n"


def test_negative_instant_in_later_part_refused():
    text = HEAD + "2,7:45,A,7,tir,arret,-10,2\n2,7:29,A,4,tir,but,6,2\n"
    _, rows, errors, _ = merge_csv_files([("a.csv", text)], part_offsets=[0, 90])
    assert [r["video_s"] for r in rows] == [96.0]
    assert len(errors) == 1 and "video_s négatif" in errors[0] and "partie 2" in errors[0], errors


def test_negative_with_comma_refused_and_zero_kept():
    text = HEAD + "2,7:45,A,7,tir,arret,\"-0,5\",2\n2,7:40,A,7,tir,arret,0,2\n2,7:29,A,4,tir,but,-0,2\n"
    _, rows, errors, _ = merge_csv_files([("a.csv", text)], part_offsets=[0, 90])
    assert sorted(r["video_s"] for r in rows) == [90.0, 90.0]
    assert len(errors) == 1 and "video_s négatif" in errors[0]


def test_first_part_negative_still_refused_by_p1_222():
    _, rows, errors, _ = merge_csv_files([("a.csv", HEAD + "1,7:45,A,7,tir,arret,-3,1\n")], part_offsets=[0, 90])
    assert not rows and any("video_s négatif" in e for e in errors)
