"""Telegram kanallarining ochiq nomini (og:title) yig'adi. Faqat o'qiydi, hech narsa yubormaydi."""
import html, json, re, time
import requests

names = open("data/tg_nomlar_in.txt").read().split()
out = {}
for u in names:
    t = ""
    for _ in range(2):
        try:
            r = requests.get(f"https://t.me/{u}", timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            m = re.search(r'<meta property="og:title" content="([^"]*)"', r.text)
            t = html.unescape(m.group(1)).strip() if m else ""
            break
        except Exception:
            time.sleep(2)
    out[u] = t
    time.sleep(0.3)
json.dump(out, open("data/tg_nomlar.json", "w"), ensure_ascii=False, indent=0)
print(json.dumps(out, ensure_ascii=False))
