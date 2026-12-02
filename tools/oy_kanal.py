"""Kanalning bir oydagi barcha postlari (hisobot uchun). Faqat o'qiydi.
Ishlatish: python tools/oy_kanal.py kanal1,kanal2 2026-11
Natija: data/oy_<kanal>.jsonl
"""
import sys, json, re, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
from monitor import web

chans, oylar = sys.argv[1].split(","), sys.argv[2].split(",")
oy = min(oylar)
for chan in chans:
    chan = chan.strip().lstrip("@")
    posts, before, seen = {}, None, set()
    for _ in range(80):
        url = f"https://t.me/s/{chan}" + (f"?before={before}" if before else "")
        _, html = web.fetch(url, 25)
        soup = BeautifulSoup(html or "", "lxml")
        msgs = soup.select("div.tgme_widget_message[data-post]")
        if not msgs:
            break
        ids = []
        for m in msgs:
            pid = int(m["data-post"].split("/")[-1]); ids.append(pid)
            t = m.select_one("time[datetime]")
            d = t["datetime"] if t else ""
            tx = m.select_one(".tgme_widget_message_text")
            posts[pid] = {
                "kanal": chan, "id": pid, "url": f"https://t.me/{chan}/{pid}", "sana": d,
                "matn": tx.get_text(" ", strip=True)[:600] if tx else "",
                "rasm": len(m.select(".tgme_widget_message_photo_wrap")),
                "video": len(m.select(".tgme_widget_message_video_player")),
                "hujjat": [x.get_text(" ", strip=True) for x in m.select(".tgme_widget_message_document_title")],
                "rasm_nisbat": [re.sub(r".*padding-top:([0-9.]+)%.*", r"\1", (p.select_one(".tgme_widget_message_photo") or {}).get("style", "")) for p in m.select(".tgme_widget_message_photo_wrap")],
                "emoji_id": [e.get("emoji-id") for e in m.select("tg-emoji")],
                "qollanmagan": bool(m.select(".media_not_supported_cont")),
            }
        oldest = min(ids)
        if oldest in seen:
            break
        seen.add(oldest)
        dates = [posts[i]["sana"] for i in ids if posts[i]["sana"]]
        if dates and min(dates)[:7] < oy:
            break
        before = oldest
        time.sleep(1)
    rows = sorted((p for p in posts.values() if p["sana"][:7] in oylar), key=lambda p: p["id"])
    Path(f"data/oy_{chan}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    print(chan, len(rows))
