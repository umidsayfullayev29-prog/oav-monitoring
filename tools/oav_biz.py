"""stat.uz «OAV biz haqimizda» sahifasidagi hujjatlarni yuklab, matnini olish (faqat o'qiydi).
Natija: data/oav_biz/links.txt va har bir PDF matni data/oav_biz/<n>.txt"""
import sys, re, io
from pathlib import Path
from urllib.parse import urljoin
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
from monitor import web
import requests

URL = sys.argv[1] if len(sys.argv) > 1 else "https://stat.uz/uz/matbuot-markazi/oav-biz-haqimizda/66720-2026-yil-uchun"
out = Path("data/oav_biz"); out.mkdir(parents=True, exist_ok=True)
_, html = web.fetch(URL, 30)
Path(out / "page.html").write_text(html or "", "utf-8")
soup = BeautifulSoup(html or "", "lxml")
links = []
for a in soup.select("a[href], iframe[src]"):
    h = a.get("href") or a.get("src")
    t = a.get_text(" ", strip=True)
    if re.search(r"\.(pdf|docx?|xlsx?)($|\?)", h, re.I) and "call-center" not in h and "qollanma" not in h:
        links.append((urljoin(URL, h), t))
(out / "links.txt").write_text("\n".join(f"{u}\t{t}" for u, t in links), "utf-8")
print(len(links))
want = [l for l in links if re.search(r"2026", l[0] + " " + l[1])] or links
import fitz
for i, (u, t) in enumerate(want[:40], 1):
    try:
        r = requests.get(u, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        if r.content[:4] == b"%PDF":
            doc = fitz.open(stream=r.content, filetype="pdf")
            txt = "\n".join(p.get_text() for p in doc)
            rows = []
            for pg in doc:
                for tb in pg.find_tables().tables:
                    for row in tb.extract():
                        rows.append([(c or "").replace("\n", " ").strip() for c in row])
            import json as _j
            (out / f"{i:02d}.json").write_text(_j.dumps({"url": u, "rows": rows}, ensure_ascii=False), "utf-8")
        else:
            txt = f"[PDF emas: {r.headers.get('content-type')}] {len(r.content)}"
        (out / f"{i:02d}.txt").write_text(f"{u}\t{t}\n\n{txt}", "utf-8")
        print(i, u, t, len(txt))
    except Exception as e:  # noqa
        print(i, u, "XATO", e)
