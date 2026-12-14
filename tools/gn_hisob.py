"""Faqat o'qish: Google News RSS bo'yicha mavzu chiqishlarini sana oraliqlarida sanash (sayt maqolalari).
Ishlatish: python tools/gn_hisob.py 2026-09-01 2026-12-14  -> data/gn_hisob.json"""
import datetime as dt, json, re, sys, time, html
from pathlib import Path
from urllib.parse import quote
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor import web  # noqa: E402

A, B = dt.date.fromisoformat(sys.argv[1]), dt.date.fromisoformat(sys.argv[2])
Q = [('"biznesni ro\'yxatga olish"', "uz", "UZ"), ('"biznesni ro‘yxatga olish"', "uz", "UZ"),
     ('"бизнесни рўйхатга олиш"', "uz", "UZ"), ('"перепись бизнеса" Узбекистан', "ru", "UZ"),
     ('"business census" Uzbekistan', "en", "US"), ('"iqtisodiy birlik" ro\'yxatga', "uz", "UZ"),
     ('"иқтисодий бирлик"', "uz", "UZ"), ('"экономических единиц" Узбекистан перепись', "ru", "UZ")]
items = {}
d = A
while d < B:
    e = min(d + dt.timedelta(days=7), B)
    for q, hl, gl in Q:
        url = (f"https://news.google.com/rss/search?q={quote(q + f' after:{d} before:{e}')}"
               f"&hl={hl}&gl={gl}&ceid={gl}:{hl}")
        try:
            _, x = web.fetch(url, 20)
        except Exception as ex:  # noqa
            print("xato", q, d, ex); continue
        for it in re.findall(r"<item>(.*?)</item>", x, re.S):
            t = html.unescape(re.sub(r"<[^>]+>", "", (re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1])).strip()
            src = re.search(r'<source url="([^"]*)"[^>]*>(.*?)</source>', it, re.S)
            pd = re.search(r"<pubDate>(.*?)</pubDate>", it)
            host = web.host_of(src.group(1)) if src else "?"
            date = dt.datetime.strptime(pd.group(1)[:25], "%a, %d %b %Y %H:%M:%S").date().isoformat() if pd else ""
            key = (host, re.sub(r"\W+", "", t.lower())[:60])
            if date and A.isoformat() <= date < B.isoformat():
                items[key] = {"host": host, "title": t, "date": date}
        time.sleep(1.2)
    d = e
out = sorted(items.values(), key=lambda x: x["date"])
(ROOT / "data/gn_hisob.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), "utf-8")
import collections
print("jami", len(out))
print(sorted(collections.Counter(x["date"][:7] for x in out).items()))
print(collections.Counter(x["host"] for x in out).most_common(25))
for x in out:
    print(x["date"], x["host"], "|", x["title"][:100])
