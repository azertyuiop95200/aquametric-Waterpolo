"""Coverage of explicitly reviewed fragments, never candidate promotion."""
from math import isfinite

def coverage(fragments):
    if not fragments:
        return None
    scope = None
    intervals = []
    seen = {}
    for row in fragments:
        if row.get("status") != "reviewed" or not row.get("review_id"):
            raise ValueError("explicit review required")
        key = tuple(row.get(k) for k in ("source_sha256", "period", "identity"))
        if type(key[1]) is not int or key[1] < 1:
            raise ValueError("invalid period")
        if not isinstance(key[0], str) or len(key[0]) != 64 or any(c not in "0123456789abcdef" for c in key[0]):
            raise ValueError("invalid source digest")
        if any(not isinstance(v, str) or not v.strip() for v in (key[2], row["review_id"])):
            raise ValueError("invalid identity or review id")
        if scope is not None and key != scope:
            raise ValueError("incompatible scope")
        scope = key
        a, b = row.get("start_second"), row.get("end_second")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v) for v in (a,b)) or not 0 <= a < b:
            raise ValueError("invalid interval")
        review_id = row['review_id']
        if review_id in seen and seen[review_id] != (a, b):
            raise ValueError('conflicting review interval')
        seen[review_id] = (a, b)
        intervals.append((a,b))
    merged = []
    for a,b in sorted(intervals):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a,b])
    return dict(source_sha256=scope[0], period=scope[1], identity=scope[2],
                observed_intervals=merged, observed_seconds=sum(b-a for a,b in merged),
                scope="reviewed_fragment_coverage_not_playing_time",
                review_ids=sorted({r["review_id"] for r in fragments}))
