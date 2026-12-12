"""Orqaga: 1-noyabrdan beri kanallardagi yangi formatdagi (veb-sahifada ko'rinmaydigan) postlarni topish.
Sessiya ishlatilmaydi — faqat t.me/s sahifalari. Natija: data/tg_yangi_queue.json (keyin jonli tekshiruvlar
ularni Telegram API orqali ~300 tadan o'qiydi). Vaqt tugasa — qayta ishga tushirilganda davom etadi."""
import json
import sys
import time
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor import web  # noqa: E402
from monitor.main import EXCLUDE_TG, TZ  # noqa: E402

import os  # noqa: E402
# Boshlanish sanasi: TG_YANGI_START=2026-12-01 (standart — 1-noyabr)
START = dt.datetime.fromisoformat(os.environ.get("TG_YANGI_START") or "2026-11-01").replace(tzinfo=TZ)
QF = ROOT / "data/tg_yangi_queue.json"
BUDGET = float(sys.argv[1]) if len(sys.argv) > 1 else 38 * 60
MIN_SUBS = 5000

src = yaml.safe_load((ROOT / "config/sources.yml").read_text("utf-8"))
chans = []
for k in ("telegram_channels", "telegram_channels_filtered"):
    for c in src.get(k) or []:
        c = str(c).strip().lstrip("@").lower()
        if c and c not in chans and c not in EXCLUDE_TG:
            chans.append(c)
q = json.loads(QF.read_text("utf-8")) if QF.exists() else {"start": START.isoformat(), "done": [], "ids": {}, "skip": []}
todo = [c for c in chans if c not in set(q["done"])]
t0 = time.monotonic()


def scan(c):
    if time.monotonic() - t0 > BUDGET:
        return c, None, "vaqt"
    try:
        _, html = web.fetch(f"https://t.me/s/{c}", 15)
    except Exception as e:  # noqa
        return c, None, f"xato: {str(e)[:60]}"
    n = web.tg_subscribers(html)
    if n is not None and n < MIN_SUBS:
        return c, [], "kichik"
    found, page = [], web.parse_tg(html)
    for _ in range(250):
        if not page:
            break
        for p in page:
            if p.get("unsupported") and p["date"] and p["date"] >= START:
                found.append([int(p["post"].rsplit("/", 1)[1]), p["date"].isoformat()])
        dates = [p["date"] for p in page if p["date"]]
        if dates and min(dates) < START:
            break
        try:
            before = min(int(p["post"].rsplit("/", 1)[1]) for p in page)
            _, html = web.fetch(f"https://t.me/s/{c}?before={before}", 15)
        except Exception:  # noqa — sahifa ochilmadi: kanal qayta ko'riladi
            return c, None, "sahifa xatosi"
        page = web.parse_tg(html)
    return c, found, ""


n_ok = 0
with ThreadPoolExecutor(6) as ex:
    futs = [ex.submit(scan, c) for c in todo]
    for f in as_completed(futs):
        c, found, why = f.result()
        if found is None:
            continue
        q["done"].append(c)
        n_ok += 1
        if why == "kichik":
            q["skip"].append(c)
        if found:
            q["ids"][c] = sorted({tuple(x) for x in found})
QF.write_text(json.dumps(q, ensure_ascii=False, indent=0), "utf-8")
total = sum(len(v) for v in q["ids"].values())
left = len([c for c in chans if c not in set(q["done"])])
print(f"Ko'rilgan kanallar: {len(q['done'])}/{len(chans)} (bu safar {n_ok}), qoldi: {left}; "
      f"yangi formatdagi postlar (1-noyabrdan): {total}, ular bor kanallar: {len(q['ids'])}")
for c, v in sorted(q["ids"].items(), key=lambda x: -len(x[1]))[:40]:
    print(f"  {c}: {len(v)}")
