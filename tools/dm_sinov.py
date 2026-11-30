"""Soxta "ikkilanadigan" topilma: haqiqiy kalit so'z qoidasi va haqiqiy shaxsiy xabar formati bilan
egasining lichkasiga "SINOV" belgisi bilan yuboriladi. Kanalga hech narsa yuborilmaydi."""
import html
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor.textutil import Matcher, snippet  # noqa: E402
from monitor.main import problem_reason, format_message  # noqa: E402
from monitor.telegram import Telegram  # noqa: E402

tg = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID"))
if "gemini" in (sys.argv[1] if len(sys.argv) > 1 else ""):
    # Gemini topgani: kanalga emas, faqat egasiga (30.11)
    rec = dict(url="https://t.me/uzbekistan24_tvnews/301133", title="Развитие животноводства в Наманганской области",
               source="t.me/uzbekistan24_tvnews", keyword="AI: chorvachilik", kind="gemini", layer="Telegram",
               ai_reason="Postda Namangan viloyatida chorvachilik rivoji haqida so'z boradi (SINOV matni).",
               snippet="", date="2026-11-28T23:18:34+05:00")
    why = problem_reason(rec)
    msg = "🧪 <b>SINOV — soxta xabar (Gemini)</b>\n⚠️ <i>" + html.escape(why) + "</i>\n" + format_message(rec)
    print(msg)
    ok = tg.send(msg, preview=False)
    print("Lichkaga yuborildi:", bool(ok))
    sys.exit(0 if ok else 1)
kw = Matcher(yaml.safe_load((ROOT / "config/keywords.yml").read_text("utf-8")))
title = "Qo‘shni davlatda aholi soni 7,3 mln kishiga yetdi"
text = (title + "\nQirg‘iziston Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, 2026-yil 1-oktabr holatiga "
        "mamlakat aholisi 7,3 mln kishiga yetdi. O‘zbekistonda esa bu ko‘rsatkich 38 mln kishidan oshgan.")
m = kw.match(text, title=title, trusted=True, local=True)
print("Qoida natijasi:", m)
if not m or m[0] != "shubhali":
    sys.exit("XATO: soxta matn 'shubhali' deb topilmadi")
rec = dict(url="https://example.uz/sinov-shubhali-xabar", title=title, source="example.uz", keyword=m[1],
           kind=m[0], snippet=snippet(text, m[2], m[3]), layer="sayt", date="2026-11-30T09:45:00+05:00")
why = problem_reason(rec)
msg = "🧪 <b>SINOV — soxta xabar</b>\n⚠️ <i>" + html.escape(why) + "</i>\n" + format_message(rec)
print(msg)
ok = tg.send(msg, preview=False)
print("Lichkaga yuborildi:", bool(ok))
sys.exit(0 if ok else 1)
