"""Diagnostika: qaysi kanallarda postlar t.me/s sahifasida "Please open Telegram to view this post"
(yangi formatlar) bo'lib ko'rinadi — biz ularning matnini o'qiy olmaymiz."""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup  # noqa: E402
from monitor import web  # noqa: E402

src = yaml.safe_load((Path(__file__).resolve().parent.parent / "config/sources.yml").read_text("utf-8"))
chans = []
for k in ("telegram_channels", "telegram_channels_filtered"):
    for c in src.get(k) or []:
        c = str(c).strip().lstrip("@").split("/")[-1].lower()
        if c and c not in chans:
            chans.append(c)


def check(c):
    try:
        _, html = web.fetch(f"https://t.me/s/{c}", 15)
    except Exception as e:  # noqa
        return c, None, None, str(e)[:60]
    soup = BeautifulSoup(html or "", "lxml")
    posts = soup.select("div.tgme_widget_message[data-post]")
    # o'qib bo'lmaydigan: matn bloki ham, rasm/video/hujjat ham yo'q, faqat "Please open Telegram" yozuvi
    bad = [p for p in posts if not p.select_one(".tgme_widget_message_text")
           and not p.select_one(".tgme_widget_message_photo_wrap, .tgme_widget_message_video_player, "
                                ".tgme_widget_message_document, .tgme_widget_message_poll, .tgme_widget_message_sticker")
           and "open telegram" in p.get_text(" ", strip=True).lower()]
    return c, len(posts), len(bad), ""


with ThreadPoolExecutor(8) as ex:
    res = list(ex.map(check, chans))
tot = sum(r[1] or 0 for r in res)
bad = sum(r[2] or 0 for r in res)
hit = sorted([r for r in res if r[2]], key=lambda r: -r[2])
lines = [f"Kanallar: {len(chans)}, tekshirilgan postlar: {tot}, o'qib bo'lmaydigan: {bad} "
         f"({100 * bad / max(tot, 1):.1f}%), shunday postli kanallar: {len(hit)}", ""]
lines += [f"{c}: {b}/{n}" for c, n, b, _ in hit[:60]]
Path("data/peek.md").write_text("\n".join(lines), "utf-8")
print("\n".join(lines))
