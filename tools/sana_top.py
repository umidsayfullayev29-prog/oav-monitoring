"""Havolalar sanasini aniqlash (faqat o'qiydi). python tools/sana_top.py URL1 URL2 ... -> data/peek.md"""
import sys, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
from monitor import web

out = []
for u in sys.argv[1:]:
    try:
        m = re.match(r"https?://t\.me/([^/]+)/(\d+)", u)
        if m:
            ch, n = m.group(1), int(m.group(2))
            _, html = web.fetch(f"https://t.me/s/{ch}?before={n + 1}", 20)
            s = BeautifulSoup(html or "", "lxml")
            p = s.select_one(f'div.tgme_widget_message[data-post="{ch}/{n}" i]')
            t = p.select_one("time[datetime]")["datetime"] if p and p.select_one("time[datetime]") else "?"
            out.append(f"{u}\t{t}")
        else:
            _, html = web.fetch(u, 20)
            a = web.extract_article(html)
            out.append(f"{u}\t{a.get('date')}\t{a.get('title', '')[:80]}")
    except Exception as e:  # noqa
        out.append(f"{u}\tXATO {e}")
Path("data/peek.md").write_text("\n".join(out), "utf-8")
print("\n".join(out))
