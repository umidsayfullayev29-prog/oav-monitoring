"""Faqat o'qish: oxirgi N kunda topilganlar ohangini Gemini bilan baholab, negativlarni logga chiqaradi.
Hech narsa yubormaydi. Ishga tushirish: tekshir.yml, mode=ohang:<kun>."""
import datetime as dt
import html
import json
import logging
import time
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor import ai  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
days = int((os.environ.get("MODE", "ohang:3").split(":") + ["3"])[1] or 3)
since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat()
recs = []
for line in (ROOT / "data/found.jsonl").read_text("utf-8").splitlines():
    r = json.loads(line)
    if r.get("found_at", "") >= since[:19] and not r.get("alt_of") and r.get("kind") in ("aniq", "shubhali"):
        recs.append(r)
print(f"{len(recs)} ta topilma, {days} kun")
neg = 0
for i in range(0, len(recs), 40):
    part = recs[i:i + 40]
    items = [(r.get("title") or "", re.sub(r"<[^>]+>", "", html.unescape(r.get("snippet") or ""))) for r in part]
    if i:
        time.sleep(20)
    res = ai.tone_batch(items)
    print("qism", i, "javob:", res)
    if res is None:
        print("Gemini javob bermadi (qism", i, ")")
        continue
    for j, why in sorted(res.items()):
        neg += 1
        r = part[j]
        print(f"NEGATIV | {r['source']} | {r.get('title','')[:90]} | {why} | {r['url']}")
print("Jami negativ:", neg)
