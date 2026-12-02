import time, httpx, re
UA = "Allenwise/1.0 (+water-polo statistics)"
c = httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": UA})
U = "https://www.extranat.fr/waterpolo/cgi-bin/wp_buteur.php"
h = c.get(U).text
opts = re.findall(r'<option([^>]*)>([^<]*)</option>', h)
champ = [(a, t.strip()) for a, t in opts if 'championnat' in a or 'data-proprietaire' in a]
for a, t in champ:
    if "Féminine" in t and "FF Natation" in t or ("data-proprietaire=\"1725\"" in a and "minine" in t):
        print("OPT", t, "|", re.sub(r"\s+", " ", a))
selects = re.findall(r'<select[^>]*name="([^"]+)"', h)
print("SELECTS", selects)
js = re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", h, flags=re.S)
print("JS", [re.sub(r"\s+"," ",j)[:1200] for j in js][:3])
# try a post for Elite F 2027
m = [ (a,t) for a,t in champ if t.endswith("Elite Féminine") and 'data-saison="2027"' in a]
if m:
    val = re.search(r'value="([^"]+)"', m[0][0]).group(1)
    time.sleep(2)
    r = c.post(U, data={"liste_saison": "2027", "liste_proprietaire": "1725", "liste_championnat": val})
    t = re.sub(r"\s+", " ", re.sub("<[^>]+>", " | ", re.sub(r"<(script|style).*?</\1>", "", r.text, flags=re.S)))
    k = t.find("Rang") if "Rang" in t else t.find("Joueu")
    print("POST", r.status_code, len(r.text), t[k-200:k+3000])
    tables = re.findall(r"<table(?![^>]*filtre).*?</table>", r.text, flags=re.S)
    print("TABLE0", re.sub(r"\s+"," ",tables[0])[:2500] if tables else None)
