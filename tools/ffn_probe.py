import json, time, httpx
UA = "Allenwise/1.0 (+water-polo statistics)"
API = "https://api.leverade.com"
c = httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/vnd.api+json"})
r = c.get(f"{API}/matches?filter=round.group.id:3705505&include=results,teams&page[size]=2").json()
print("=== INCLUDED", json.dumps(r.get("included", []))[:2500])
print("=== META", json.dumps(r.get("meta")), json.dumps(r.get("links"))[:300])
page = 1
while True:
    j = c.get(f"{API}/tournaments?filter=delegation.id:2517&page[size]=100&page[number]={page}").json()
    for t in j["data"]:
        a = t["attributes"]
        if a["gender"] == "female":
            print("=== T", t["id"], a["name"], a["status"], t["relationships"]["season"]["data"]["id"], a["created_at"][:10])
    if len(j["data"]) < 100:
        break
    page += 1
for q in ["periods?filter=match[type]:match,match.id:145313786", "periods?filter=match.type:match,match.id:145313786",
          "matches/145313786/periods", "rankings?filter=tournament.id:1340059", "tournaments/1340059?include=statistics"]:
    rr = c.get(f"{API}/{q}")
    print("===", rr.status_code, q, rr.text[:600].replace("\n", " "))
h = httpx.Client(timeout=20, headers={"User-Agent": UA})
for wait in (0, 10, 30, 60):
    time.sleep(wait)
    rr = h.get("https://waterpolo.ffnatation.fr/en/tournament/1340059/ranking")
    print("=== HTML after", wait, "s:", rr.status_code, rr.headers.get("retry-after"), len(rr.text))
