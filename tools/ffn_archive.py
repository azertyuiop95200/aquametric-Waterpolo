"""Build data/ffn_archive/<tournament>.json for finished FFN women's championships (Leverade API)."""
import json, pathlib, sys
sys.path.insert(0, "source")
from services import leverade_api as lv

out = pathlib.Path("source/data/ffn_archive")
out.mkdir(parents=True, exist_ok=True)
get = lv.default_get_json()
for t in lv.discover_women_tournaments(get):
    if t["status"] != "finished":
        continue
    snap = lv.build_snapshot(get, t["id"])
    played = sum(1 for m in snap["matches"] if m["home_score"] is not None)
    print(t["id"], snap["competition"], snap["season"], len(snap["matches"]), "matchs", played, "joués",
          {k: len(v) for k, v in snap["standings"].items()})
    (out / f"{t['id']}.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
