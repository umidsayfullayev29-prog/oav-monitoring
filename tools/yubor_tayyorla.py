"""Qo'lda yuboriladiganlarni tayyorlash (faqat o'qiydi): Google havolalarini asl manzilga aylantiradi,
berilgan kanallarning SANA dan keyingi postlarini tekshiradi. Natija: data/manual_send.json (yuborish — alohida 'send')."""
import datetime as dt, json, re, sys, html as H
from pathlib import Path
import yaml
from googlenewsdecoder import gnewsdecoder
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import web  # noqa
from monitor.textutil import Matcher, snippet  # noqa
from monitor.main import tg_title  # noqa
ROOT = Path(__file__).resolve().parent.parent
kw = Matcher(yaml.safe_load((ROOT / "config/keywords.yml").read_text("utf-8")))
sent = {json.loads(l)["url"].lower().rstrip("/") for l in open(ROOT / "data/found.jsonl", encoding="utf-8")}
sent |= set((ROOT / "data/manual_sent.txt").read_text().split()) if (ROOT / "data/manual_sent.txt").exists() else set()
SINCE = dt.datetime(2026, 11, 30, 19, 0, tzinfo=dt.timezone.utc)      # 01.12.2026 00:00 Toshkent
items = []
for g in (ROOT / "data/yubor_google.txt").read_text().split():
    try:
        r = gnewsdecoder(g, interval=1)
        url = r.get("decoded_url") if r.get("status") else None
    except Exception as e:  # noqa
        url = None; print("decode xato", e)
    if not url:
        print("ANIQLANMADI", g[:80]); continue
    try:
        _, h = web.fetch(url, 20)
        a = web.extract_article(h)
        text, title, date = a.get("text", ""), a.get("title") or "", a.get("date")
    except Exception as e:  # noqa
        print("OCHILMADI", url, e); continue
    m = kw.match(text, title=title)
    print(f"SAYT | {url} | {title[:90]} | {date} | {m[0] if m else 'MOS EMAS'} | {snippet(text, m[2], m[3], 90) if m else ''}")
    items.append({"url": url, "title": title, "date": (date.astimezone(dt.timezone(dt.timedelta(hours=5))).date().isoformat() if date else None),
                  "match": m[0] if m else None})
for c in ["kazinformuzbek", "diyor24uz"]:
    url = f"https://t.me/s/{c}"
    for _ in range(15):
        _, h = web.fetch(url, 15)
        ps = web.parse_tg(h)
        if not ps:
            break
        for p in ps:
            if not p["date"] or p["date"] < SINCE or p["unsupported"]:
                continue
            m = kw.match(p["text"], title=tg_title(p["text"]), local=True)
            u = f"https://t.me/{p['post']}"
            if m and u.lower() not in sent:
                d = p["date"].astimezone(dt.timezone(dt.timedelta(hours=5)))
                print(f"TG | {u} | {tg_title(p['text'])[:90]} | {d:%d.%m %H:%M} | {m[0]} | {snippet(p['text'], m[2], m[3], 90)}")
                items.append({"url": u, "title": tg_title(p["text"])[:200], "date": d.date().isoformat(), "match": m[0]})
        if min(p["date"] for p in ps if p["date"]) < SINCE:
            break
        url = f"https://t.me/s/{c}?before={min(int(p['post'].split('/')[1]) for p in ps)}"
(ROOT / "data/manual_send.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
print("JAMI", len(items))
