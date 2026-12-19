"""P3-690 : page « Coder le match », téléphone 360–390 px (sonde Chromium, passage 378). Le journal des actions
(8 colonnes : P, chrono, équipe, bonnet, type, issue, situation, boutons ▶ ✎ ✕) faisait 338 px dans un cadre de 336 px
(390 px) ou 306 px (360 px) : barre de défilement horizontale, colonne des boutons coupée de 2 à 32 px. Marges des
cellules réduites sur écran étroit → 336/336 et 306/306 (contrôlé dans Chromium), rien n'est masqué."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journal_cells_tighter_on_narrow_screens():
    s = (ROOT / "templates" / "match_coding.html").read_text(encoding="utf-8")
    assert ".log{max-height:36vh;overflow:auto}@media(max-width:420px){.log td,.log th{padding:4px 2px}}" in s
    assert "td,th{border-bottom:1px solid var(--g);padding:4px 5px;text-align:left}" in s   # grand écran inchangé
