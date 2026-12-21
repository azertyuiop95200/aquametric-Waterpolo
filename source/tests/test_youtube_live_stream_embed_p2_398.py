"""P2-398 : lien du lecteur intégré d'un DIRECT de chaîne (« /embed/live_stream?channel=UC… », code d'intégration du
site d'un club) ou d'une liste de lecture (« /embed/videoseries?list=… ») : « live_stream » / « videoseries » (11
caractères) étaient pris pour l'identifiant d'une vidéo — lecteur du rapport vide, liens horodatés morts. Ils sont
maintenant traités comme une liste de lecture : pas une vidéo précise."""
from services.video import timestamped_video_url, youtube_embed, youtube_video_id
from services.youtube_parts import parse_links

LIVE = "https://www.youtube.com/embed/live_stream?channel=UCabcdefghijklmnopqrstuv"
SERIES = "https://www.youtube.com/embed/videoseries?list=PLabcdef"


def test_channel_live_and_playlist_embeds_are_not_video_ids():
    for url in (LIVE, SERIES, LIVE.replace("www.youtube.com", "www.youtube-nocookie.com")):
        assert youtube_embed(url) is None, url
        assert youtube_video_id(url) == ""
        assert "watch?v=" not in timestamped_video_url(url, 95)  # avant : « watch?v=live_stream&t=95s » (lien mort)


def test_real_embed_ids_unchanged():
    assert youtube_video_id("https://www.youtube.com/embed/dQw4w9WgXcQ?start=30") == "dQw4w9WgXcQ"
    assert youtube_video_id("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share") == "dQw4w9WgXcQ"
    # Un identifiant réel qui commence comme le mot réservé reste lu.
    assert youtube_video_id("https://youtu.be/live_stre4m") == "live_stre4m"


def test_multi_part_list_refuses_channel_live_with_clear_message():
    parts, errors = parse_links("https://youtu.be/dQw4w9WgXcQ\n" + LIVE)
    assert len(parts) == 1 and len(errors) == 1 and "n'est pas un lien de vidéo YouTube" in errors[0]
