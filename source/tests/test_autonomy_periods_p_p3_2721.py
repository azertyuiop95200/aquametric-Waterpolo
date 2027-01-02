"""P3-2721 (lacune 711) : interpréteur (`/matches/{id}/autonomy`) — « Quarts-temps observés » et « Q1 00:00 → 01:29 »
sous un compteur « Périodes observées », alors que les pages Statistiques / rapport disent « P1 »."""
from pathlib import Path

import jinja2

from services.rating_labels import install_rating_labels

ROOT = Path(__file__).resolve().parents[1]


def _render(**ctx):
    src = (ROOT / "templates" / "autonomy.html").read_text(encoding="utf-8")
    body = src[src.index('<div class="twocol">'):]
    body = body[:body.index("</section></div>") + len("</section></div>")]
    env = jinja2.Environment()
    install_rating_labels(env)
    return env.from_string(body).render(**ctx)


def test_periodes_en_p():
    html = _render(periods=[{"period": 1, "start_second": 0, "end_second": 89, "confidence": 0.8, "evidence_count": 3}],
                   observations=[{"second": 12, "normalized_text": "1-0 7:40", "period": 2, "clock_seconds": 460,
                                  "ocr_confidence": 0.9},
                                 {"second": 20, "normalized_text": "1-0", "period": None, "clock_seconds": None,
                                  "ocr_confidence": 0.5}])
    assert "Périodes observées" in html and "Quarts-temps" not in html
    assert "<b>P1</b>" in html and "<b>Q1</b>" not in html
    assert "P2 · chrono 07:40" in html and "Période — · chrono —" in html


def test_aucune_periode():
    html = _render(periods=[], observations=[])
    assert "Aucune limite de période" in html and "quart-temps" not in html
