"""Orqaga (1-noyabrdan) yangi formatdagi Telegram postlaridan topilganlarni kanalga yuborish.

Asosiy monitoring bilan solishtiriladi — takror ketmaydi:
  * havolasi yoki sarlavhasi oldin topilganlar (jonli monitoring, oldingi orqaga tekshiruvlar) — o'tkaziladi;
  * shu nashrning kanalga allaqachon ketgan xabari bilan bir xil (sayt maqolasi, boshqa til, o'sha kanal) —
    o'tkaziladi;
  * o'zaro takrorlar — bittasi qoladi;
  * shubhali / Gemini — kanalga emas, ro'yxatda alohida.
Ishlatish: tg_yangi_yubor.py dry | send
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor.main import (DATA, CHANNEL_START, ARCHIVE_CHAT, problem_reason, channel_text, NOW, outlet_tk)  # noqa: E402
from monitor import versions as ver  # noqa: E402
from monitor.telegram import Telegram  # noqa: E402

MODE = sys.argv[1] if len(sys.argv) > 1 else "dry"


def load(p):
    out = []
    if p.exists():
        for line in p.read_text("utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def keys(r):
    # sarlavha faqat shu nashr ichida takror: boshqa kanal ko'chirgani — alohida chiqish
    o = r.get("outlet") or ver.site_key(r.get("url") or "")
    return {r["k"]} | set(r.get("xk") or []) | ({outlet_tk(o, r["tk"])} if r.get("tk") else set())


new_p = DATA / "bf" / "tg_yangi.jsonl"
new = []
seen = set()
for r in load(new_p):
    if r["k"] not in seen:
        seen.add(r["k"])
        new.append(r)

known = load(DATA / "found.jsonl")
for fp in sorted(DATA.glob("bf*/*.jsonl")):
    if fp.name != new_p.name:
        known += load(fp)
known_keys = set()
for r in known:
    known_keys |= keys(r)
sent_keys = set()
for name in ("backfill_sent.txt", "manual_sent.txt"):
    fp = DATA / name
    if fp.exists():
        sent_keys |= set(fp.read_text("utf-8").split())
sent_recs = [r for r in known if r["k"] in sent_keys or (
    (r.get("found_at") or "") >= CHANNEL_START and not r.get("alt_of") and not problem_reason(r))]
by_outlet = {}
for r in sent_recs:
    by_outlet.setdefault(r.get("outlet") or ver.site_key(r["url"]), []).append(r)

chosen, review, dup_known, dup_story, dup_self = [], [], [], [], []
for r in sorted(new, key=lambda x: x.get("date") or ""):
    if r["k"] in sent_keys:
        continue                                   # oldingi yuborishda ketgan
    if keys(r) & known_keys:
        dup_known.append(r)
        continue
    o = r.get("outlet") or ver.site_key(r["url"])
    twin = next((s for s in by_outlet.get(o, []) if ver.same_story(r, s)), None)
    if twin:
        r["_twin"] = twin["url"]
        dup_story.append(r)
        continue
    if any(ver.same_story(r, c) for c in chosen if (c.get("outlet") == r.get("outlet"))):
        dup_self.append(r)
        continue
    if problem_reason(r):
        review.append(r)
        continue
    chosen.append(r)

lines = ["# Yangi formatdagi Telegram postlari — 1-noyabrdan (orqaga)", "",
         f"Tayyorlandi: {NOW.strftime('%d.%m.%Y %H:%M')}. Topilgan: {len(new)}.", "",
         f"- Kanalga yuboriladi: **{len(chosen)}**",
         f"- Asosiy monitoring oldin topgan (havola/sarlavha): {len(dup_known)}",
         f"- Asosiy monitoring kanalga yuborgan xabar bilan bir xil: {len(dup_story)}",
         f"- O'zaro takror: {len(dup_self)}",
         f"- Tekshirish kerak (kanalga emas): {len(review)}", "", "## Kanalga yuboriladi", ""]
lines += [f"- {(r.get('date') or '')[:10]} · {r['source']} · [{(r.get('title') or '')[:110]}]({r['url']})"
          for r in chosen]
lines += ["", "## Asosiy monitoring yuborgan xabar bilan bir xil (yuborilmaydi)", ""]
lines += [f"- {r['url']} ↔ {r['_twin']}" for r in dup_story]
lines += ["", "## Tekshirish kerak", ""]
lines += [f"- {r['url']} — {problem_reason(r)}" for r in review]
(DATA / "tg_yangi_report.md").write_text("\n".join(lines) + "\n", "utf-8")
print("\n".join(lines[:9]))

if MODE == "send":
    if not ARCHIVE_CHAT or not os.environ.get("TG_BOT_TOKEN"):
        sys.exit("XATO: kanal (ARCHIVE_CHAT) yoki token berilmagan — hech narsa yuborilmadi")
    ch = Telegram(os.environ.get("TG_BOT_TOKEN"), ARCHIVE_CHAT)
    n_ok = n_fail = 0
    with (DATA / "backfill_sent.txt").open("a", encoding="utf-8") as f:
        for r in chosen:
            mid = ch.send(channel_text(r, r["url"]), silent=True, preview_url=r["url"])
            if mid and mid > 0:          # -1 — kanal/token yo'q (haqiqatda yuborilmagan)
                f.write(r["k"] + "\n")
                f.flush()
                with (DATA / "qolda.jsonl").open("a", encoding="utf-8") as q:
                    q.write(json.dumps({"url": r["url"], "title": r.get("title", ""), "date": (r.get("date") or "")[:10],
                                        "sent_at": NOW.isoformat(timespec="seconds"), "via": "orqaga (yangi format)",
                                        "k": r["k"]}, ensure_ascii=False) + "\n")
                n_ok += 1
            else:
                n_fail += 1
            time.sleep(3.2)       # kanalga daqiqasiga 20 tadan oshmasin
    print(f"Kanalga yuborildi: {n_ok}, xato: {n_fail}")
    Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID")).send(
        f"📚 Yangi formatdagi postlar (1-noyabrdan): kanalga yuborildi <b>{n_ok}</b>, xato {n_fail}, "
        f"tekshirish kerak {len(review)}", preview=False)
