"""Nega tushib qoldi: berilgan maqola havolalari uchun monitoringning sayt bosqichini takrorlaydi (faqat o'qiydi).
1) sayt sahifalari/RSS/sitemap'dan bu havola topiladimi; 2) maqola matni ochiladimi; 3) kalit so'z mos keladimi."""
import concurrent.futures as cf, sys
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import web  # noqa
from monitor.main import Run  # noqa
from monitor.textutil import Matcher, snippet  # noqa
ROOT = Path(__file__).resolve().parent.parent
src = yaml.safe_load((ROOT / "config/sources.yml").read_text("utf-8"))
kw = Matcher(yaml.safe_load((ROOT / "config/keywords.yml").read_text("utf-8")))
r = Run.__new__(Run)
r.feeds, r.checked, r.stats, r.errors, r.baseline_new = {}, {}, {}, {}, set()
r.src, r.kw, r.fetch_pool = src, kw, cf.ThreadPoolExecutor(8)
sites = {s["domain"]: s for s in src.get("sites", [])}
for url in sys.argv[1:]:
    d = web.host_of(url)
    site = sites.get(d) or next((s for k, s in sites.items() if web.same_site(url, k)), None)
    print("=" * 80, "\n", url)
    if not site:
        print("  SAYT RO'YXATDA YO'Q"); continue
    r.baseline_done = {site["domain"]}
    print("  looks_like_article:", web.looks_like_article(url))
    cands = r.site_scan(site)
    found = [c for c in cands if web.norm_url(c["url"]) == web.norm_url(url)]
    print(f"  saytdan topilgan havolalar: {len(cands)}, RSS: {r.stats[site['domain']]['feeds']}, shu havola bormi: {bool(found)}")
    try:
        _, h = web.fetch(url, 20)
        a = web.extract_article(h)
        t = a.get("text", "")
        print(f"  matn uzunligi: {len(t)}, sarlavha: {a.get('title')!r}, sana: {a.get('date')}")
        print("  desc:", (a.get("desc") or "")[:300])
        if len(t) < 300:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(h, "lxml")
            print("  <p> soni:", len(soup.find_all("p")), "| HTML uzunligi:", len(h))
            boxes = []
            for el in soup.find_all(["article", "div", "section", "main"]):
                tl = sum(len(p.get_text(" ", strip=True)) for p in el.find_all("p", recursive=False))
                if tl > 150:
                    boxes.append((tl, el.name, " ".join(el.get("class") or []), el.get("id")))
            for b in sorted(boxes, reverse=True)[:6]:
                print("   ", b)
            body = soup.get_text(" ", strip=True)
            i = body.find("комитет")
            print("  sahifa matnida 'комитет':", i, body[max(0, i - 150):i + 100] if i >= 0 else "")
        try:   # monitoringning to'liq maqola bosqichi (yopiq maqola qoidasi va h.k.)
            r.site_domains = set(sites)
            r.mark_checked = lambda u: None
            r.add_found = lambda **k: print("  handle_article ->", k["kind"], getattr(k["kind"], "why", None))
            r.handle_article({"url": url, "source": site["domain"], "layer": "sayt", "title": "", "date": None}, a)
            print("  handle_article tugadi")
        except Exception as e:  # noqa
            print("  handle_article XATO:", repr(e))
        m = kw.match(t, title=a.get("title") or "")
        print("  moslik:", m[:2] if m else None, "|", snippet(t, m[2], m[3], 80) if m else t[-300:].replace("\n", " "))
    except Exception as e:  # noqa
        print("  OCHILMADI:", e)
