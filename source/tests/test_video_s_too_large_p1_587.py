"""P1-587 : instant vidéo absurde (« 1e300 », millisecondes ou horodatage collés dans video_s) importé alors que la
durée de la vidéo du match est inconnue : le rapport et la chronologie affichaient un instant de 300 chiffres
(« 2777…:36:00 ») et un lien « ▶ » vers le vide. Désormais, comme P1-225 : instant retiré, événement gardé, signalé."""
from analytics.app_bridge import MAX_VIDEO_S, merge_csv_files
from analytics.cli import generate_report

HEAD = "periode,chrono,equipe,joueur,type,issue,video_s\n"


def test_absurd_instant_cleared_event_kept_without_known_duration():
    csv_text = HEAD + "1,7:30,A,5,tir,but,1e300\n1,7:00,B,3,tir,but,5400000\n1,6:00,A,4,tir,but,86400\n1,5:00,A,4,tir,arret,95\n"
    for duration in (None, 0, float("nan"), "x"):
        conflicts = []
        text, parsed, errors, _ = merge_csv_files([("m.csv", csv_text)], conflicts=conflicts, video_duration_s=duration)
        assert len(parsed) == 4 and not errors  # les 3 buts restent comptés
        assert "1e300" not in text and "5400000" not in text
        assert "86400" in text and ",95" in text  # 24 h pile et instants plausibles gardés
        notes = [c for c in conflicts if c.startswith("instant vidéo")]
        assert len(notes) == 2 and all("24 h" in n and "à vérifier" in n for n in notes), notes
        assert all(len(n) < 300 for n in notes)
        html, _ = generate_report(text)
        assert "1000000000" not in html and "5400000" not in html


def test_known_duration_rule_unchanged():
    conflicts = []
    text, _, _, _ = merge_csv_files([("m.csv", HEAD + "1,7:30,A,5,tir,but,1e300\n")], conflicts=conflicts,
                                    video_duration_s=3600)
    assert "1e300" not in text
    assert any("1:00:00" in c for c in conflicts)
    assert MAX_VIDEO_S == 86400
