"""P3-586 : messages de la page de codage écrits par JavaScript quand une correction retire une joueuse liée
(« passeuse décisive #7 retirée », « gardienne retirée ») : le participe, non adjacent au nom ou absent des
accords connus, restait au féminin sur un match masculin (« passeur décisif #7 retirée », « gardien retirée »).
Formulation « retrait de la … » : accordée au masculin par le même moteur (Python et wording-men.js)."""
import re
from pathlib import Path

from analytics.wording import masculinize_text

SRC = Path(__file__).resolve().parents[1]
PAGE = (SRC / "templates" / "match_coding.html").read_text(encoding="utf-8")
PUSHES = re.findall(r"extra\.push\('([^']*)'", PAGE)


def test_no_feminine_participle_after_player_word_in_coding_messages():
    assert PUSHES
    bad = [m for m in PUSHES if re.search(r"(joueuse|gardienne|passeuse)\b.*\bretirée", m)]
    assert not bad, bad


def test_removal_messages_masculinize_fully():
    msgs = [m for m in PUSHES if m.startswith("retrait de la")]
    assert len(msgs) >= 4
    for m in msgs:
        out = masculinize_text(m.replace("#", "#7"))
        assert not re.search(r"joueuse|gardienne|passeuse|décisive #|retirée", out), out
        assert out.startswith("retrait du "), out
    assert masculinize_text("retrait de la passeuse décisive #7") == "retrait du passeur décisif #7"
    assert masculinize_text("retrait de la gardienne") == "retrait du gardien"
