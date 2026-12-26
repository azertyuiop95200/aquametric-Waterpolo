"""P2-1460 : vidéo commencée en cours de match (bandeau « 4 - 3 » dès la première image, sonde du passage 543).

Les buts déjà au score à la première lecture, faite dès la première image, étaient listés « À chercher sur la vidéo »
avec un lien « revoir » vers 0 s : ils ont été marqués avant le début de la vidéo et y sont introuvables.
"""
from services.analysis_diagnostics import analysis_diagnostics, goals_reconciliation
from tests.test_goals_across_video_parts_p1_865 import _capture


def _obs(first, goals_at=((20, "g"), (41, "d")), start=(4, 3), end=60, step=2):
    out = []
    for t in range(first, end, step):
        left = start[0] + sum(1 for g, s in goals_at if s == "g" and g <= t)
        right = start[1] + sum(1 for g, s in goals_at if s == "d" and g <= t)
        out.append({"second": float(t), "home_score": left, "away_score": right, "ocr_confidence": .9, "period": 3,
                    "clock_seconds": 300 - t, "raw_text": f"MARSEILLE {left} - {right} SETE 3RD"})
    return out


def _gr(first):
    auto = _capture(1, 0.0, _obs(first))["automatic"]
    return analysis_diagnostics(auto, [])["goals_reconciliation"]


def test_buts_au_score_des_la_premiere_image_dits_avant_la_video():
    gr = _gr(0)
    assert (gr["total"], gr["located"], gr["missing"], gr["unfilmed"]) == (9, 2, 7, 7)
    labels = [r["label"] for r in gr["ranges"]]
    assert labels == ["gauche du bandeau : buts n° 1 à 4, déjà au score à la première lecture du tableau (0,0 s) : "
                      "marqués avant le début de la vidéo, non filmés",
                      "droite du bandeau : buts n° 1 à 3, déjà au score à la première lecture du tableau (0,0 s) : "
                      "marqués avant le début de la vidéo, non filmés"]
    assert all(r["before_video"] for r in gr["ranges"])


def test_premiere_lecture_a_quelques_secondes_reste_a_verifier():
    gr = _gr(3)
    assert gr["unfilmed"] == 0
    assert gr["ranges"][0]["label"].endswith("(3,0 s) : marqués avant le début de la vidéo ou dans ses 3,0 s premières")
    late = _gr(9)  # première lecture à 9 s : tableau peut-être masqué, rien n'est affirmé
    assert late["unfilmed"] == 0 and not any(r["before_video"] for r in late["ranges"])
    assert late["ranges"][0]["label"].endswith("déjà au score à la première lecture du tableau (9,0 s)")


def test_page_sans_lien_revoir_pour_les_buts_non_filmes():
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader("templates"))
    src = env.loader.get_source(env, "analysis_scoreboard_evidence.html")[0]
    start = src.index('{% set gr =')
    block = src[start:src.index("{% endif %}</div>{% endif %}", start) + len("{% endif %}</div>{% endif %}")]

    class M:  # match avec vidéo
        id, video_path, video_url = 7, "x.mp4", ""

    def render(gr):
        return env.from_string(block).render(snapshot={"diagnostics": {"goals_reconciliation": gr}}, match=M(),
                                             video_prefix="/matches/7/video/at?t=")
    html = render(_gr(0))
    assert "Dont 7 marqués avant le début de la vidéo" in html and "revoir" not in html
    assert "À chercher sur la vidéo" not in html
    html = render(_gr(3))
    assert "Dont" not in html and "À chercher sur la vidéo" in html and html.count("revoir") == 2
