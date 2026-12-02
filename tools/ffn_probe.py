"""Diagnostic: Leverade public API (powers waterpolo.ffnatation.fr)."""
import json, sys, time, httpx

UA = "Allenwise/1.0 (+water-polo statistics)"
API = "https://api.leverade.com"
URLS = [
    f"{API}/matches?filter=round.group.id:3705505&include=results,teams&page[size]=2",
    f"{API}/results?filter=match.id:145313786",
    f"{API}/teams/15891576",
    f"{API}/teams?filter=group.id:3705505",
    f"{API}/seasons/9094",
    f"{API}/tournaments?filter=delegation.id:2517&page[size]=50",
    f"{API}/tournaments?filter=manager.id:572277&page[size]=50",
    f"{API}/periods?filter=match.id:145313786",
    f"{API}/matchstats?filter=match.id:145313786",
    f"{API}/facts?filter=match.id:145313786",
    f"{API}/actions?filter=match.id:145313786",
    f"{API}/participants?filter=match.id:145313786",
    f"{API}/statistics?filter=tournament.id:1340059",
    f"{API}/groups/3705505/statistics",
    f"{API}/tournaments/1340059/statistics",
    f"{API}/teamstats?filter=match.id:145313786",
    f"{API}/profiles?filter=team.id:15891576",
    f"{API}/licenses?filter=team.id:15891576",
]
with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/vnd.api+json"}) as c:
    for url in URLS:
        time.sleep(1.0)
        try:
            r = c.get(url)
            print(f"=== {r.status_code} {url} retry-after={r.headers.get('retry-after')} rl={r.headers.get('x-ratelimit-remaining')}")
            print(r.text[:1100].replace("\n", " "))
        except Exception as e:
            print(f"=== ERR {e!r} {url}")
