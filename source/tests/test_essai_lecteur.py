"""R113 : l'essai d'un lecteur garde le nouveau lecteur seulement s'il fait mieux, sinon remet tout comme avant."""
import json

import numpy as np

from tracking3d.essai_lecteur import try_reader


def _write_pix(res, label):
    pix = np.full((1, 10, 3), np.nan, np.float32)
    pix[0, :, 0], pix[0, :, 1], pix[0, :, 2] = 500, 400, 20
    np.savez(res / "pix_joueuses.npz", ids=np.array(["1"]), labels=np.array([label]), pix=pix, f_start=0, stride=1)


def _setup(tmp_path, before_label):
    res = tmp_path / "resultats"
    res.mkdir()
    _write_pix(res, before_label)
    (res / "lectures_numeros.json").write_text('["anciennes"]', encoding="utf-8")
    (tmp_path / "politique_identites.json").write_text(json.dumps({"no_link_p": 0.9, "coupe_lectures": True}))
    return res


def test_keeps_reader_when_better(tmp_path):
    res = _setup(tmp_path, "N4")                        # avant : faux (attendu B7)

    def replay(reread):
        if reread:
            _write_pix(res, "N7")
            (res / "lectures_numeros.json").write_text('["nouvelles"]', encoding="utf-8")
    out = try_reader(tmp_path, "lecteur_numeros_v12.npz", [[5, 500, 400, 20, "B7"]], replay)
    assert out["garde"] and out["apres"]["justes"] == 1
    pol = json.loads((tmp_path / "politique_identites.json").read_text())
    assert pol == {"no_link_p": 0.9, "lecteur": "lecteur_numeros_v12.npz"}


def test_restores_everything_when_worse(tmp_path):
    res = _setup(tmp_path, "N7")                        # avant : juste

    def replay(reread):
        if reread:
            _write_pix(res, "N4")
            (res / "lectures_numeros.json").write_text('["nouvelles"]', encoding="utf-8")
        else:
            _write_pix(res, "N7")
    out = try_reader(tmp_path, "lecteur_numeros_v12.npz", [[5, 500, 400, 20, "B7"]], replay)
    assert not out["garde"]
    assert json.loads((tmp_path / "politique_identites.json").read_text()) == {"no_link_p": 0.9}
    assert (res / "lectures_numeros.json").read_text() == '["anciennes"]'
