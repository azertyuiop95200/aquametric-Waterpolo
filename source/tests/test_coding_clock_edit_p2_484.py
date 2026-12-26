"""P2-484 : période et chrono d'une action corrigés sur place dans la liste de la page de codage (clic sur le chrono) :
format « période m:ss », chrono jamais au-delà de la durée de la période (prolongation 5+ = durée de prolongation),
tirs au but exclus ; instant vidéo, joueuse, issue inchangés."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def _handler():
    start = SRC.index("function render(){")
    block = SRC[start:SRC.index("$('#count')", start)]
    assert 'class="evClock"' in block
    return block[block.index("querySelector('.evClock').onclick="):block.index("// P2-485")]


def test_clock_handler_validates_period_and_length():
    h = _handler()
    assert "if(e.periode==9)return" in h and "if(r===null)return" in h
    assert r"^([1-6])\s+(\d{1,2}):([0-5]\d)$" in h  # P2-1182 : 6 = Prol. 2
    assert "per>=5&&+$('#otLen').value" in h and "$('#perLen').value" in h
    assert "if(sec>len)" in h
    assert "e.periode=per;e.chrono=ck;" in h and "save()" in h
    for field in ("video_s", "e.joueur", "e.issue"):
        assert field not in h


def test_engine_rejects_clock_beyond_period_like_the_page():
    from analytics.app_bridge import validate_payload
    ev = {"periode": 2, "chrono": "8:30", "equipe": "A", "joueur": "4", "type": "perte", "issue": ""}
    _, parsed, errors, _ = validate_payload({"events": [ev], "duree_periode": "8"})
    assert not parsed and errors  # la page refuse avant envoi ce que le moteur refuserait
