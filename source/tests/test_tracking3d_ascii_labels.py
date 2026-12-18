"""P2-622 : les textes dessinés par OpenCV (polices Hershey) doivent être ASCII, sinon OpenCV 4.x (version de
production) affiche « ?? » à la place de chaque caractère accentué (« ??quipe ?? N??mes »)."""
from types import SimpleNamespace

import numpy as np

import tracking3d.render as render
from tracking3d.render import ascii_text, save_heatmaps


def test_ascii_text_retire_accents_et_ponctuation_typographique():
    assert ascii_text("Équipe · Nîmes n°7") == "Equipe - Nimes no7"
    assert ascii_text("Cœur – «Léa»") == 'Coeur - "Lea"'
    assert ascii_text(12) == "12"
    assert ascii_text("北京").isascii()


def test_cartes_de_chaleur_titres_ascii(tmp_path, monkeypatch):
    drawn = []
    real = render.cv2.putText

    def spy(img, text, *a, **k):
        drawn.append(text)
        return real(img, text, *a, **k)

    monkeypatch.setattr(render.cv2, "putText", spy)
    cfg = SimpleNamespace(pool=SimpleNamespace(length=25.0, width=20.0))
    heat = {"Équipe · Nîmes": np.ones((20, 25)), "Sète n°7": np.zeros((20, 25))}
    save_heatmaps(heat, cfg, tmp_path / "cartes.png", cols=2)
    assert (tmp_path / "cartes.png").exists()
    assert drawn == ["Equipe - Nimes", "Sete no7"]
    assert all(t.isascii() for t in drawn)
