import time, httpx, re
UA = "Allenwise/1.0 (+water-polo statistics)"
c = httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": UA})
for u in ["https://ffn.extranat.fr/webffn/wp_buteur.php?idact=wp", "https://ffn.extranat.fr/webffn/wp_stat.php?idact=wp", "https://ffn.extranat.fr/webffn/wp_calendar.php?idact=wp"]:
    time.sleep(2)
    h = c.get(u).text
    i = h.find("Nous travaillons")
    seg = h[max(0, h.find('id="content"') if 'id="content"' in h else i-3000):i+200]
    print("===", u, len(h))
    print("  SCRIPTS", re.findall(r'<script[^>]*src="([^"]+)"', h)[:15])
    print("  IFRAMES", re.findall(r'<iframe[^>]*src="([^"]+)"', h))
    print("  SELECTS", [re.sub(r"\s+"," ",s)[:400] for s in re.findall(r"<select.*?</select>", h, flags=re.S)][:5])
    print("  INLINE", [re.sub(r"\s+"," ",s)[:500] for s in re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", h, flags=re.S) if "ajax" in s.lower() or "fetch" in s.lower() or ".php" in s][:5])
    print("  NEAR", re.sub(r"\s+", " ", seg)[-1500:])
