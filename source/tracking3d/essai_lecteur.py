"""R113 : essai sûr d'un lecteur de numéros sur un quart-temps.

1. mesure AVANT : numéros affichés aux bonnets lus à l'œil (repères), d'après pix_joueuses.npz ;
2. sauvegarde de la politique du quart-temps et des lectures en cache ;
3. pose du lecteur dans la politique, relecture des bonnets (relire=1) ;
4. mesure APRÈS sur les mêmes repères ;
5. garde le lecteur seulement si les numéros justes ne baissent pas ET les faux ne montent pas, et qu'au moins l'un
   des deux s'améliore ; sinon remet politique + lectures et rejoue sans relire.

Les repères sont [image, u, v, r, "A11"] (A = équipe A, B = équipe B), comme pour la route diag-identites."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np


def measure(res_dir, anchors):
    """Compte justes / faux / sans numéro (même règle que diag-identites : bonne équipe ET bon numéro)."""
    from .identity import _interp_pix
    fp = Path(res_dir) / "pix_joueuses.npz"
    out = {"justes": 0, "faux": 0, "sans_numero": 0, "erreurs": {}}
    if not fp.exists():
        out["sans_numero"] = len(anchors)
        return out
    z = np.load(fp)
    X = np.stack([_interp_pix(np.asarray(px, float)[:, :2]) for px in z["pix"]])
    labs, fs, st = [str(v) for v in z["labels"]], int(z["f_start"]), int(z["stride"])
    for fr, u, v, r, lab in anchors:
        k = int(round((float(fr) - fs) / st))
        if not 0 <= k < X.shape[1]:
            out["sans_numero"] += 1
            continue
        dd = np.hypot(X[:, k, 0] - float(u), X[:, k, 1] - float(v))
        if not np.isfinite(dd).any() or np.nanmin(dd) > max(20.0, 1.5 * float(r)):
            out["sans_numero"] += 1
            continue
        aff = labs[int(np.nanargmin(dd))]
        if not any(ch.isdigit() for ch in aff) or "?" in aff:
            out["sans_numero"] += 1
            continue
        f = aff.lstrip("G")
        same = ("".join(c for c in lab if c.isdigit()) == "".join(c for c in f if c.isdigit())
                and {"A": "B", "B": "N"}.get(lab[:1]) == f[:1])
        if same:
            out["justes"] += 1
        else:
            out["faux"] += 1
            key = f"{lab}->{aff}"
            out["erreurs"][key] = out["erreurs"].get(key, 0) + 1
    return out


def better(after, before):
    return (after["justes"] >= before["justes"] and after["faux"] <= before["faux"]
            and (after["justes"] > before["justes"] or after["faux"] < before["faux"]))


def try_reader(job_dir, reader, anchors, replay, extra_policy=None):
    """replay(reread: bool) rejoue le quart-temps (route rejouer-ballon). Renvoie le compte rendu."""
    job_dir = Path(job_dir)
    res = job_dir / "resultats"
    pol_f = job_dir / "politique_identites.json"
    cache = res / "lectures_numeros.json"
    old_pol = pol_f.read_text(encoding="utf-8") if pol_f.exists() else None
    bak = res / "lectures_numeros_avant_essai.json"
    if cache.exists():
        shutil.copyfile(cache, bak)
    before = measure(res, anchors)
    pol = json.loads(old_pol) if old_pol else {}
    pol.pop("coupe_lectures", None)          # essai interrompu du 20/12 : jamais gardé
    pol.update(extra_policy or {})
    pol["lecteur"] = reader
    pol_f.write_text(json.dumps(pol, ensure_ascii=False), encoding="utf-8")
    replay(True)
    after = measure(res, anchors)
    keep = better(after, before)
    if not keep:
        if old_pol is None:
            pol_f.unlink(missing_ok=True)
        else:
            restored = json.loads(old_pol)
            restored.pop("coupe_lectures", None)
            pol_f.write_text(json.dumps(restored, ensure_ascii=False), encoding="utf-8")
        if bak.exists():
            shutil.copyfile(bak, cache)
        replay(False)
    return {"lecteur": reader, "avant": before, "apres": after, "garde": keep,
            "politique": json.loads(pol_f.read_text(encoding="utf-8")) if pol_f.exists() else {}}
