"""Archive every FFN women's championship: results/standings (Leverade API) and full scorer rankings (Extranat)."""
import json, pathlib, sys
from datetime import datetime, timezone
sys.path.insert(0, "source")
from services import leverade_api as lv
from services import extranat_wp as ex

out = pathlib.Path("source/data/ffn_archive")
out.mkdir(parents=True, exist_ok=True)
get = lv.default_get_json()
for t in lv.discover_women_tournaments(get):
    snap = lv.build_snapshot(get, t["id"])
    played = sum(1 for m in snap["matches"] if m["home_score"] is not None)
    print(t["id"], snap["competition"], snap["season"], len(snap["matches"]), "matchs", played, "joués")
    (out / f"{t['id']}.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
rankings = ex.fetch_all()
for k, rows in rankings.items():
    print("buteuses", k, len(rows), rows[0] if rows else None)
(out / "extranat_scorers.json").write_text(json.dumps(
    {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "source": ex.SCORERS_URL, "rankings": rankings},
    ensure_ascii=False, indent=1), encoding="utf-8")
