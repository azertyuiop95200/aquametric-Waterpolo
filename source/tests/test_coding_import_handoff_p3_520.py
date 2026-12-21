"""P3-520 : « Importer » du journal de codage passe les fichiers au formulaire d'import complet (options par fichier :
A / B inversées, période déclarée, joueuse absente = 0) ; l'envoi direct reste en secours ; le formulaire ne perd ni le
codage non enregistré (« Ajouter ») ni ne remplace sans confirmation."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def test_quick_import_hands_files_to_full_form_with_per_file_options():
    assert 'id="serverImport"' in HTML and 'data-swap-target="codingSwapFiles"' in HTML
    assert "new DataTransfer()" in HTML and "SFF.files=dt.files" in HTML
    assert "SFF.dispatchEvent(new Event('change'" in HTML  # déclenche les options par fichier (stats-swap-files.js)
    # noms d'équipes / catégorie saisis sur la page transmis au formulaire
    assert "[['equipe_a','#nA'],['equipe_b','#nB'],['categorie','#cat']]" in HTML
    # ordre : transfert d'abord, envoi direct seulement si le transfert est impossible
    i_hand, i_fd = HTML.index("if(handOff(fs))return;"), HTML.index("fs.forEach(f=>fd.append('files',f))")
    assert i_hand < i_fd


def test_full_form_submit_confirms_replace_and_saves_pending_coding_before_append():
    assert "SF.addEventListener('submit'" in HTML
    assert "e.preventDefault();clearTimeout(timer);await push();if(!dirty)SF.submit()" in HTML
    assert "Remplacer les '+st.ev.length+' événements du codage par les fichiers importés" in HTML
