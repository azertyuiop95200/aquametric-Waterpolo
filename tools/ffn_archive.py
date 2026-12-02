import time, httpx, re
UA = "Allenwise/1.0 (+water-polo statistics)"
c = httpx.Client(timeout=25, follow_redirects=True, headers={"User-Agent": UA})
def show(u, n=2500):
    time.sleep(2)
    r = c.get(u)
    html = r.text
    body = html[html.find("Statistiques Calendrier Fédéral"):] if False else html
    main = re.sub(r"<(script|style).*?</\1>", "", html, flags=re.S)
    i = main.find("Classement des buteu") if "buteur" in u else main.find("<form")
    print("===", r.status_code, len(html), u)
    forms = re.findall(r"<form.*?</form>", html, flags=re.S)
    for f in forms[:4]:
        print("  FORM", re.sub(r"\s+", " ", f)[:1500])
    links = sorted(set(re.findall(r'href="([^"]*wp_[^"]*)"', html)))
    print("  WPLINKS", links[:60])
    txt = re.sub(r"\s+", " ", re.sub("<[^>]+>", " | ", main))
    j = txt.find("Licence") if "Licence" in txt else len(txt)//2
    print("  TEXT", txt[-n:])
show("https://ffn.extranat.fr/webffn/wp_buteur.php?idact=wp")
show("https://ffn.extranat.fr/webffn/wp_stats.php?idact=wp", 800)
show("https://ffn.extranat.fr/webffn/wp_results.php?idact=wp", 1500)
