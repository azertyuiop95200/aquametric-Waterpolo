"""P2-684 : page résultat d'une vidéo importée en plusieurs fichiers, téléphone 390 px (sonde Chromium, passage 375).
Le tableau des parties (partie, fichier, début dans le rapport, durée, son = 5 colonnes) recevait la largeur minimale
de 720 px des grands tableaux : début et durée — l'information utile — étaient hors écran à droite sans indice.
Désormais un tableau de 5 colonnes passe en largeur naturelle s'il tient alors dans son cadre (sinon 720 px comme
avant), et un nom de fichier long peut se couper."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_five_column_tables_try_natural_width_when_they_fit():
    js = (ROOT / "static" / "premium-product.js").read_text(encoding="utf-8")
    assert "r.cells.length))<=4) table.classList.add('aq-table-narrow');" in js          # P2-628 inchangé
    assert ("else if(Math.max(0,...[...table.rows].slice(0,3).map(r=>r.cells.length))<=5&&wrap.clientWidth>0)"
            "{table.classList.add('aq-table-narrow');if(table.scrollWidth>wrap.clientWidth+1)"
            "table.classList.remove('aq-table-narrow')}") in js


def test_video_part_file_name_can_wrap():
    html = (ROOT / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert '<td>{{p.index}}</td><td style="overflow-wrap:anywhere">{{p.name}}</td>' in html


def test_cache_key_bumped():
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert "premium-product.js?v=12.2.0.5&r=20261219" in base


def test_five_column_table_in_closed_details_fitted_on_first_open():
    """P2-685 : cadre de largeur 0 au chargement (<details> fermé) → essai fait à la première ouverture."""
    js = (ROOT / "static" / "premium-product.js").read_text(encoding="utf-8")
    assert "document.addEventListener('toggle',ev=>{const d=ev.target;if(!d||!d.open||!d.querySelectorAll)return;" in js
    assert ".aq-table-wrap>table.aq-table:not(.aq-table-narrow):not([data-aq-fit])" in js
    assert "if(t.scrollWidth>w.clientWidth+1)t.classList.remove('aq-table-narrow')})},true);" in js
