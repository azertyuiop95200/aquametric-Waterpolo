"""P1-2273 (sonde 667 `sonde_youtube_capture.py --duree 8 --vitesse 1 --duree-lien --sans-but-lille --xml`) : lien YouTube
UNIQUE dont le lecteur a relevé la durée, capturé seulement sur son début (« Terminer » cliqué tôt). Le diagnostic disait
« Vidéo arrêtée avant la fin du match … non filmées » et le contrôle du codage « le but codé après ce moment n'a pas été
filmé », alors que la suite du lien existe : elle n'est pas encore mesurée. Durée du lien inconnue : inchangé."""
import json

from tests.test_capture_short_end_p3_1733 import PART1, _client_match


def _note_duration(mid, seconds):
    from db import SessionLocal
    from match_stats_models import MatchYoutubeParts
    from models import Match
    with SessionLocal() as db:
        m = db.get(Match, mid)
        db.add(MatchYoutubeParts(match_id=mid, owner_id=m.owner_id, parts_json=json.dumps(
            [{"url": m.video_url, "video_id": "AAAAAAAAAAA", "duration_s": seconds}])))
        db.commit()


def test_lien_unique_capture_courte_duree_connue():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    short = [r for r in PART1 if r["second"] < 300]                     # Q1 : de 8:00 à 3:10, lien de 16:00
    mid, page, _ = _client_match(client, [(0, short)], "https://youtu.be/AAAAAAAAAAA")
    assert "Vidéo arrêtée avant la fin du match" in page                # durée du lien inconnue : inchangé
    _note_duration(mid, 960.0)
    page = client.get(f"/matches/{mid}/analysis/result").text
    stats = client.get(f"/matches/{mid}/statistiques").text
    from tests.test_team_sheet_only_board_check_result_p3_1630 import _text
    page, stats = _text(page), _text(stats)
    assert "Vidéo arrêtée avant la fin du match" not in page, page[:6000]
    assert "Lien capturé seulement sur 4:50 (durée du lien : 16:00, dernière capture) : de 4:50 à 16:00 du lien, pas encore mesuré" in page
    assert "recapturer le lien en entier (ou coder ce passage sur son lecteur)" in page
    assert ("Capture arrêtée avant la fin du lien (dernière lecture du tableau : Q1 3:10, à 290,3 s du lien) : de 4:50 à "
            "16:00 (fin du lien, capturé seulement sur 4:50), pas encore mesuré") in page
    assert "ce qui s’en joue après 16:00 n’est pas dans le lien (non filmé)" in page
    assert "La vidéo s’arrête avant la fin du match." not in stats
    assert "lien capturé seulement sur 4:50 (durée du lien : 16:00)" in stats


def test_lien_unique_capture_entiere_inchangee():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid, _, _ = _client_match(client, [(0, PART1)], "https://youtu.be/AAAAAAAAAAA")
    _note_duration(mid, 960.0)
    from tests.test_team_sheet_only_board_check_result_p3_1630 import _text
    page = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert "Lien capturé seulement" not in page and "Capture arrêtée avant la fin du lien" not in page
