import time, httpx, re
UA = "Allenwise/1.0 (+water-polo statistics)"
c = httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": UA})
for u in ["https://www.extranat.fr/waterpolo/cgi-bin/wp_buteur.php", "https://www.extranat.fr/waterpolo/cgi-bin/wp_stat.php"]:
    time.sleep(2)
    r = c.get(u); h = r.text
    print("===", r.status_code, len(h), u)
    print("  FORMS", [re.sub(r"\s+"," ",f)[:2500] for f in re.findall(r"<form.*?</form>", h, flags=re.S)][:3])
    print("  LINKS", sorted(set(re.findall(r'href="([^"]+)"', h)))[:50])
    print("  TEXT", re.sub(r"\s+", " ", re.sub("<[^>]+>", " | ", re.sub(r"<(script|style).*?</\1>", "", h, flags=re.S))))[:2500])
