"""data/manual_send.json dagi qo'lda tasdiqlangan topilmalarni arxiv kanaliga yuborish (bir marta)."""
import os, sys, json, time, html
import datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor.telegram import Telegram
DATA = Path(__file__).resolve().parent.parent / "data"
ROOT = Path(__file__).resolve().parent.parent
items = json.loads((ROOT / "data/manual_send.json").read_text("utf-8"))
sent_p = ROOT / "data/manual_sent.txt"
sent = set(sent_p.read_text().split()) if sent_p.exists() else set()
ch = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("ARCHIVE_CHAT"))
with sent_p.open("a") as f:
    for it in items:
        if it["url"] in sent:
            continue
        if it.get("tg"):     # Telegram posti: monitoring formati (havola + vaqt)
            lines = [html.escape(it["url"]), it["tg"]]
        else:
            lines = [html.escape(it["url"]), f"📰 <b>{html.escape(it['title'])}</b>"]
        if it.get("date") and not it.get("tg"):
            y, m, d = it["date"].split("-")
            lines.append(f"🗓 {d}.{m}.{y}")
        mid = ch.send("\n".join(lines), silent=True, preview_url=it["url"])
        if isinstance(mid, int) and mid > 0:    # faqat haqiqatan yuborilgani belgilanadi
            f.write(it["url"] + "\n"); f.flush()
            print("OK", it["url"])
            with (DATA / "qolda.jsonl").open("a", encoding="utf-8") as q:
                q.write(json.dumps({"url": it["url"], "title": it.get("title", ""), "date": it.get("date"),
                                    "sent_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                    "via": "qo'lda"}, ensure_ascii=False) + "\n")
        else:
            print("YUBORILMADI", it["url"])
        time.sleep(3.2)
