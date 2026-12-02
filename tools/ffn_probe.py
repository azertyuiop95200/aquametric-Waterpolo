"""Diagnostic: fetch FFN / Leverade pages from a CI runner and save them for inspection."""
import pathlib, sys, time, httpx

UA = "Allenwise/1.0 (+water-polo statistics)"
URLS = [
    "https://waterpolo.ffnatation.fr/en/tournament/1340059/summary",
    "https://waterpolo.ffnatation.fr/en/tournament/1340059/ranking",
    "https://waterpolo.ffnatation.fr/tournament/1340059/ranking",
    "https://waterpolo.ffnatation.fr/en/tournament/1340059/statistics",
    "https://waterpolo.ffnatation.fr/en/tournament/1340059/calendar/3705505",
    "https://waterpolo.ffnatation.fr/en/tournament/1340059/match/145313786/results",
    "https://waterpolo.ffnatation.fr/tournament/1340059/match/145313786/results",
    "https://waterpolo.ffnatation.fr/en/tournaments",
    "https://waterpolo.ffnatation.fr/tournaments",
    "https://api.leverade.com/tournaments/1340059",
    "https://api.leverade.com/matches?filter=tournament.id:1340059&page[size]=5",
]
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "probe")
out.mkdir(parents=True, exist_ok=True)
with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": UA}) as c:
    for i, url in enumerate(URLS):
        time.sleep(1.5)
        try:
            r = c.get(url)
            body = r.text
            print(f"{r.status_code} {len(body):>8} {r.headers.get('content-type','')[:30]:30} {url}")
            (out / f"{i:02d}.html").write_text(f"<!-- {url} {r.status_code} -->\n" + body)
        except Exception as e:
            print(f"ERR {e!r} {url}")
