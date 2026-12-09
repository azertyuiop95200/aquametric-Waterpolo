"""P3-62 : « time_continue=45 » (lien « Regarder sur YouTube » d'un lecteur intégré) = instant de départ.

``services.video.timestamped_video_url`` le traitait déjà comme un instant (retiré avant d'ajouter ``t=``) mais
``analysis_product_routes._source_start_second`` le lisait 0 : départ de portée manuelle et du lecteur incohérents.
"""
from analysis_product_routes import _source_start_second


def test_time_continue_is_read_as_start_second():
    assert _source_start_second("https://www.youtube.com/watch?v=abcdefghijk&time_continue=45") == 45.0
    assert _source_start_second("https://www.youtube.com/watch?v=abcdefghijk&time_continue=1m30s") == 90.0


def test_explicit_t_still_wins_and_bad_values_stay_zero():
    assert _source_start_second("https://www.youtube.com/watch?v=abcdefghijk&t=12&time_continue=45") == 12.0
    assert _source_start_second("https://www.youtube.com/watch?v=abcdefghijk&time_continue=inf") == 0.0
    assert _source_start_second("https://www.youtube.com/watch?v=abcdefghijk") == 0.0
