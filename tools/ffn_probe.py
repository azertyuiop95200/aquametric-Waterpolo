"""Diagnostic: Leverade public API (powers waterpolo.ffnatation.fr)."""
import json, sys, time, httpx

UA = "Allenwise/1.0 (+water-polo statistics)"
API = "https://api.leverade.com"
URLS = [
    f"{API}/tournaments/1340059",
    f"{API}/matches?filter=tournament.id:1340059&page[size]=5",
    f"{API}/tournaments/1340059/groups",
    f"{API}/groups?filter=tournament.id:1340059",
    f"{API}/groups/3705505",
    f"{API}/groups/3705505/rounds",
    f"{API}/rounds?filter=group.id:3705505",
    f"{API}/matches/145313786",
    f"{API}/matches/145313786?include=results,teams",
    f"{API}/rounds/19751405/matches",
    f"{API}/matches?filter=round.group.id:3705505&page[size]=3",
    f"{API}/groups/3705505/standings",
    "https://waterpolo.ffnatation.fr/en/tournament/1340059/ranking",
]
with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/vnd.api+json"}) as c:
    for url in URLS:
        time.sleep(1.0)
        try:
            r = c.get(url)
            print(f"=== {r.status_code} {url} retry-after={r.headers.get('retry-after')} rl={r.headers.get('x-ratelimit-remaining')}")
            print(r.text[:1500].replace("\n", " "))
        except Exception as e:
            print(f"=== ERR {e!r} {url}")
