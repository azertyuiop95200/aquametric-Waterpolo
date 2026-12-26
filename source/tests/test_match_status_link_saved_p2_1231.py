"""P2-1231 : un match « lien enregistré » (créé sur téléphone, ou avec un fichier de stats et un lien) n'a reçu aucune
image ; la liste des matchs / le tableau de bord / le calendrier doivent le dire, pas seulement « Lien enregistré »."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _label(status):
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)))
    macro = env.get_template("_match_status.html").module.label
    return str(macro(status))


def test_lien_enregistre_indique_video_non_analysee():
    for status in ("source_link_saved", "url_reference_ready"):
        assert "Lien enregistré · vidéo non analysée" in _label(status)
    assert "Lien enregistré · à capturer" in _label("url_capture_required")
    assert "Analyse prête" in _label("browser_capture_analyzed")
    assert "statut inconnu" in _label("statut_inconnu")  # valeur inconnue conservée lisible
