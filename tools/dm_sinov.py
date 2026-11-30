"""Soxta "ikkilanadigan" topilma: haqiqiy kalit so'z qoidasi va haqiqiy shaxsiy xabar formati bilan
egasining lichkasiga "SINOV" belgisi bilan yuboriladi. Kanalga hech narsa yuborilmaydi."""
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor.textutil import Matcher, snippet  # noqa: E402
from monitor.main import problem_reason, format_message  # noqa: E402
from monitor.telegram import Telegram  # noqa: E402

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
msg = "🧪 <b>SINOV — soxta xabar</b>\n⚠️ <i>" + why + "</i>\n" + format_message(rec)
print(msg)
tg = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID"))
ok = tg.send(msg, preview=False)
print("Lichkaga yuborildi:", bool(ok))
sys.exit(0 if ok else 1)
