import time, httpx, re
UA = "Allenwise/1.0 (+water-polo statistics)"
c = httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": UA})
urls = [
 "https://clupik.com/", "https://www.clupik.com/", "https://clupik.pro/", "https://clupik.app/",
 "https://clupik.com/fr/tournament/1340059/summary",
 "https://www.leverade.com/fr/tournament/1340059/summary",
 "https://leverade.com/en/tournament/1340059/summary",
 "https://granvillewaterpolo.clupik.com/",
 "https://www.granvillewaterpolo.com/",
]
for u in urls:
    time.sleep(2)
    try:
        r = c.get(u)
        t = re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", re.sub(r"<(script|style).*?</\1>", "", r.text, flags=re.S)))
        print("===", r.status_code, str(r.url), "|", t[:300])
        links = sorted(set(re.findall(r'href="([^"]*(?:tournament|clupik|leverade|stat)[^"]*)"', r.text)))[:15]
        print("    links:", links)
    except Exception as e:
        print("=== ERR", u, e)
