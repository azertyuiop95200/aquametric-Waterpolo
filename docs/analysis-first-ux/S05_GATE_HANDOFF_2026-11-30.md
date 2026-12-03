# S05 — passation I, 2026-11-30

PR75 HEAD 29fbf448b0559fa21dd1ed8b33f325292b34f322, base b94cee693562fb19836af49746f8f3d94bf9c7c3, ouverte. CI dédiée 46340999536, job 141592381486 success. CI générale 46340999557: verify et calibrated-http success; live-release-fourteen failure, étape 2 `Verify live release fourteen and isolated guest report`. Le diagnostic SHA obsolète du run précédent figure au registre S05; les logs de ce nouveau run ne sont pas vérifiés ici. I: corriger le gate partagé et confirmer le nouveau run avant compositions. Aucun changement de workflow partagé.

Test indépendant exécuté localement, Python stdlib, 3/3 OK: clés numériques converties en chaînes et zéro observé conservé; null distinct de zéro; NaN rejeté par sérialisation stricte. Scope synthétique, pas test du producteur ni du snapshot. Clés concernées: sent, unattributed_passers, control_video_seconds. Reproduction:

```python
import json
wire = lambda x: json.loads(json.dumps(x, allow_nan=False))
assert wire({'sent': {2: 1}, 'unattributed_passers': 0}) == {'sent': {'2': 1}, 'unattributed_passers': 0}
assert wire({'unattributed_passers': None}) != wire({'unattributed_passers': 0})
try:
    wire({'control_video_seconds': float('nan')})
except ValueError:
    pass
else:
    raise AssertionError('NaN accepted')
```

Aucun point de jalon, aucune fusion, aucun déploiement. Consommateur: I.
