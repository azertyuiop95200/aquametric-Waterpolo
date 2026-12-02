import time, httpx, re
UA = "Allenwise/1.0 (+water-polo statistics)"
c = httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": UA})
def show(u):
    time.sleep(2)
    try:
        r = c.get(u)
        t = re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", re.sub(r"<(script|style).*?</\1>", "", r.text, flags=re.S)))
        print("===", r.status_code, len(r.text), str(r.url), "|", t[:700])
        links = sorted(set(re.findall(r'href="([^"]+)"', r.text)))
        print("    links:", [l for l in links if "wp" in l.lower() or "php" in l][:40])
        return r.text
    except Exception as e:
        print("=== ERR", u, e)
        return ""
show("https://ffn.extranat.fr/webffn/wp_calendar.php?idact=wp")
show("https://ffn.extranat.fr/webffn/wp_results.php?idact=wp")
show("https://ffn.extranat.fr/webffn/wp_rankings.php?idact=wp")
show("https://ffn.extranat.fr/webffn/competitions.php?idact=wp")
