"""P2-485 : une action codée pour la mauvaise équipe passe à l'autre depuis la liste de la page de codage (clic sur
l'équipe, confirmation) ; noms importés et gardienne adverse retirés (ils désignaient des joueuses de l'autre camp),
bonnets gardés mais signalés à vérifier ; instant vidéo, période, chrono, issue inchangés."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")


def test_team_cell_handler():
    start = SRC.index("function render(){")
    block = SRC[start:SRC.index("$('#count')", start)]
    assert 'class="evTeam"' in block
    h = block[block.index("querySelector('.evTeam').onclick="):block.index("bd.onclick=")]
    assert "confirm(" in h and "))return;" in h
    assert "e.equipe==='B'?'A':'B'" in h and "e.equipe=to;" in h
    assert "delete e.nom;" in h and "delete e.nom_joueur2" in h and "e.gardienne=''" in h
    assert "vérifier le(s) bonnet(s)" in h and "save()" in h
    for field in ("video_s", "e.issue", "e.periode", "e.chrono", "e.joueur="):
        assert field not in h
