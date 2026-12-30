"""P2-2162 (sonde 656 `sonde_un_fichier_pause.py --duree 8 --reimport-after-parts --position 1 --sans-chrono --dater`) :
journal à temps vidéo (période sans chrono) codé sur le fichier « Match.mp4 », importé alors qu'une partie (89 s) a été
placée AVANT lui dans la vidéo du match. Ses instants sont décalés : 2 lignes refusées (« période 2 du fichier ≠
période 1 lue au tableau ») et le but de 30 s daté P1 2:30 (dans la partie ajoutée), sans un mot sur la cause. Un
avertissement dit maintenant que, décalées du début de la partie 2, toutes les lignes concorderaient (rien n'est décalé)."""
from analytics.app_bridge import merge_csv_files


def _obs(second, period, clock):
    return dict(second=second, period=period, clock_seconds=clock, ocr_confidence=0.9)


# partie 1 (ajoutée avant) : P1 3:00 → 1:31 de 0 à 89 s ; partie 2 (Match.mp4) : P1 1:30 → 0:00 puis P2 8:00 → …
OBS = ([_obs(s, 1, 180 - s) for s in range(0, 89, 2)]
       + [_obs(89 + s, 1, 90 - s) for s in range(0, 91, 2)]
       + [_obs(89 + 90 + s, 2, 480 - s) for s in range(0, 120, 2)])
TEXT = "periode,video_s,equipe,joueur,type,issue\n1,30,A,4,tir,but\n2,160,B,9,tir,but\n2,175,A,7,tir,but\n"


def test_hint_when_shift_by_part_start_fits_every_line():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("Match.csv", TEXT)], scoreboard=OBS, part_offsets=[0, 89],
                                           conflicts=conflicts)
    assert len(errors) == 2 and all("période 2 du fichier ≠ période 1" in e for e in errors)
    hint = [c for c in conflicts if "semblent comptés depuis le début de la partie 2" in str(c)]
    assert hint, conflicts
    assert "(qui commence à 89 s)" in hint[0] and "les 3 lignes à dater" in hint[0] and "rien n'est décalé" in hint[0]
    assert len(parsed) == 1  # rien n'est décalé d'office


def test_no_hint_when_lines_already_fit_or_single_part():
    good = "periode,video_s,equipe,joueur,type,issue\n1,119,A,4,tir,but\n2,249,B,9,tir,but\n"
    conflicts = []
    merge_csv_files([("Match.csv", good)], scoreboard=OBS, part_offsets=[0, 89], conflicts=conflicts)
    assert not any("semblent comptés" in str(c) for c in conflicts)
    conflicts = []
    merge_csv_files([("Match.csv", TEXT)], scoreboard=OBS, conflicts=conflicts)
    assert not any("semblent comptés" in str(c) for c in conflicts)
