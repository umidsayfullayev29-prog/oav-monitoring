"""Diagnostika: t.me/s sahifasidagi bitta postning HTML tuzilishi (yangi Telegram formatlarini ko'rish uchun).
Ishlatish: peek_html.py <kanal> <post_raqami>"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup  # noqa: E402
from monitor import web  # noqa: E402

chan, num = sys.argv[1], sys.argv[2]
_, html = web.fetch(f"https://t.me/s/{chan}?before={int(num) + 1}", 20)
soup = BeautifulSoup(html, "lxml")
m = soup.select_one(f'div.tgme_widget_message[data-post="{chan}/{num}"]')
if not m:
    sys.exit("post topilmadi")
for t in m.select("svg, style, script"):
    t.decompose()
out = re.sub(r"\s+", " ", str(m))
out = re.sub(r' style="[^"]{60,}"', ' style="…"', out)
print(out[:6000])
Path("data/peek.md").write_text(out, "utf-8")
