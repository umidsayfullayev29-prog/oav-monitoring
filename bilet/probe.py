"""Bilet kuzatuvi — o'qish testi. Hech narsa yubormaydi."""
import re, json, requests
H = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*"}
s = requests.Session(); s.headers.update(H)
def show(tag, r):
    print(f"== {tag}: {r.status_code} {r.url}\n{r.text[:1500]}\n")
for base in ["https://eticket.uzrailpass.uz", "https://eticket.railway.uz"]:
    try:
        r = s.get(base + "/", timeout=30); print("==", base, r.status_code, r.url, len(r.text))
        js = re.findall(r'src="([^"]+\.js)"', r.text)
        print("js:", js[:10])
        for j in js[:8]:
            u = j if j.startswith("http") else base + "/" + j.lstrip("/")
            t = s.get(u, timeout=30).text
            print(u, len(t))
            print(sorted(set(re.findall(r'["\'`](/?api/[A-Za-z0-9_/\-{}$.]+)', t)))[:80])
    except Exception as e: print(base, "XATO", e)
B = "https://eticket.uzrailpass.uz"
for path, body in [
    ("/api/v3/handbook/trains/list", {"directions":{"forward":{"date":"2026-12-26","depStationCode":"2900000","arvStationCode":"2900800"}}}),
    ("/api/v1/trains/availability/space/between/stations", {"direction":[{"depDate":"26.12.2026","fullday":True,"type":"Forward"}],"stationFrom":"2900000","stationTo":"2900800","detailNumPlaces":1,"showWithoutPlaces":0}),
]:
    try:
        xs = s.cookies.get("XSRF-TOKEN")
        h = {"Content-Type":"application/json"}
        if xs: h["X-XSRF-TOKEN"] = xs
        show(path, s.post(B + path, json=body, headers=h, timeout=30))
    except Exception as e: print(path, "XATO", e)
for u in ["https://min-prices.aviasales.ru/calendar_preload?origin=TAS&destination=BHK&depart_date=2026-12-26&one_way=true&currency=uzs",
          "https://min-prices.aviasales.ru/price_matrix?origin_iata=TAS&destination_iata=BHK&depart_start=2026-12-26&depart_range=2&currency=uzs"]:
    try: show("avia", s.get(u, timeout=30))
    except Exception as e: print(u, "XATO", e)
