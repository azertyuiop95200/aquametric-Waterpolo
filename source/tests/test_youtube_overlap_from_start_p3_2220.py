"""P3-2220 (lacune 661, comme P3-2212 pour les fichiers importés) : deux liens YouTube d'un même match dont le second reprend
dès le DÉBUT du premier (toute la vidéo 1 revue : même vidéo capturée deux fois) : seul « la vidéo 2 reprend environ
1 min 30 s avant la fin de la vidéo 1 » était dit, sans « même vidéo capturée deux fois ? »."""
from analytics.cli import generate_report
from tests.test_youtube_parts_overlap_p1_1544 import _aggregate


def test_whole_previous_video_replayed_said():
    auto = _aggregate(0, 4)  # vidéo 2 : reprend au même instant de jeu que la vidéo 1 (0 s)
    win = auto["overlap_windows"][0]
    assert win.get("from_start") is True and win["kind"] == "youtube" and win["seconds"] >= 87
    assert any("elle reprend dès le début de la vidéo 1 : même vidéo capturée deux fois ?" in str(x)
               for x in auto["limitations"])
    html, errors = generate_report("periode,chrono,equipe,joueur,type,issue,video_s\n1,2:00,A,4,tir,but,60\n",
                                   team_names=("Granville", "Lille"), meta={"fichiers_recouvrement": [win]})
    assert not errors
    assert "(elle reprend dès le début de la vidéo 1 : même vidéo capturée deux fois ?)" in html


def test_partial_overlap_unchanged():
    auto = _aggregate(50, 4)  # 40 s de recouvrement
    assert "from_start" not in auto["overlap_windows"][0]
    assert not any("capturée deux fois" in str(x) for x in auto["limitations"])
    html, _ = generate_report("periode,chrono,equipe,joueur,type,issue,video_s\n", team_names=("Granville", "Lille"),
                              meta={"fichiers_recouvrement": auto["overlap_windows"]})
    assert "capturée deux fois" not in html
