"""OAV monitoring: qo'mita haqidagi chiqishlarni topib, Telegram'ga yuboradi.

Ishga tushirish:  python -m monitor.main
Muhit o'zgaruvchilari: TG_BOT_TOKEN, TG_CHAT_ID (bo'lmasa xabarlar faqat logga chiqadi)
"""
import os
import re
import sys
import json
import time
import threading
import html
import hashlib
import logging
import datetime as dt
import urllib.parse as up
import concurrent.futures as cf
from pathlib import Path

import yaml
import feedparser

from .textutil import Kind, Matcher, snippet, norm
from . import web
from .telegram import Telegram
from . import versions as ver
from . import gnews
from . import ai

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"      # GitHub Actions cache'da saqlanadi
DATA = ROOT / "data"        # repoga commit qilinadi
TZ = dt.timezone(dt.timedelta(hours=5))
NOW = dt.datetime.now(TZ)

RUN_BUDGET = int(os.environ.get("RUN_BUDGET_SEC", "200"))  # bitta ishga tushish uchun soniya
MAX_SEND = int(os.environ.get("MAX_SEND", "80"))
MAX_AGE_DAYS = 4          # bundan eski maqolalar yuborilmaydi
# Qayta ko'rib chiqish rejimi: BACKFILL_SINCE=2026-11-01 — shu sanadan beri hamma manbalar qayta tekshiriladi
BACKFILL_SINCE = os.environ.get("BACKFILL_SINCE", "").strip()
BF_SINCE = dt.datetime.fromisoformat(BACKFILL_SINCE).replace(tzinfo=TZ) if BACKFILL_SINCE else None
CHANNEL_START = "2026-11-24T21:25"
BF_DIR = os.environ.get("BF_DIR", "bf").strip() or "bf"   # qayta ko'rish natijalari papkasi (data/<BF_DIR>)
BF_PART = os.environ.get("BF_PART", "").strip()          # sites:0/6 | tg:1/3 | search
BF_DEADLINE = int(os.environ.get("BF_DEADLINE_SEC", "17400"))   # shu vaqtdan beri topilmalar kanalga ketmoqda
if BF_SINCE:
    MAX_AGE_DAYS = (NOW - BF_SINCE).days + 1
    STATE = ROOT / "state_bf"
CHECKED_KEEP_DAYS = 21
EXCLUDE_HOSTS = {"stat.uz", "siat.stat.uz"}
# O'zimizning Telegram kanallar — OAV hisoblanmaydi
EXCLUDE_TG = {"statistikaoav", "statistika_rasmiy", "uzstataxborot", "census_2026", "census_2026_lotin",
              "uzstat", "uzstat_official", "stat_uz"}
ARCHIVE_CHAT = os.environ.get("ARCHIVE_CHAT", "").strip()   # topilmalar ketadigan kanal (@statistikaoav)
MAX_GNEWS_DECODE = 600 if BF_SINCE else 30
LANG_PRIORITY = {"uz": 0, "ўз": 1, "ru": 2, "en": 3}

log = logging.getLogger("oav")
T0 = time.monotonic()


def elapsed():
    return time.monotonic() - T0


def h(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", "ignore")).hexdigest()[:16]


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


# Orqaga (1-noyabrdan): yangi formatdagi postlar ro'yxati (tools/tg_yangi_skan.py), har tekshiruvda ~300 tadan.
# _v2: 30.11 dagi birinchi o'qish matnni ololmagan (eski Telethon "rich message"ni tanimagan) — qaytadan.
ORQAGA_Q = DATA / "tg_yangi_queue.json"
ORQAGA_DONE = DATA / "tg_yangi_done_v2.txt"
ORQAGA_OUT = DATA / "bf" / "tg_yangi.jsonl"
ORQAGA_PER_RUN = 300


def rich_text(rm):
    """Telegram'ning yangi formatdagi ("rich message") posti: bloklardan (sarlavha, xatboshi, ro'yxat, rasm izohi)
    oddiy matn va havolalar. Har bir blok — alohida qator; birinchi qator odatda sarlavha."""
    lines, links = [], []

    def walk(x, out):
        if isinstance(x, dict):
            t = x.get("_", "")
            if t == "TextPlain":
                if isinstance(x.get("text"), str):
                    out.append(x["text"])
                return
            if t == "TextUrl" and x.get("url"):
                links.append(x["url"])
            for k, v in x.items():
                if k not in ("_", "photos", "documents"):
                    walk(v, out)
        elif isinstance(x, list):
            for v in x:
                walk(v, out)

    for b in (getattr(rm, "blocks", None) or []):
        out = []
        walk(b.to_dict() if hasattr(b, "to_dict") else b, out)
        line = re.sub(r"[ \t]+", " ", "".join(out)).strip()
        if line:
            lines.append(line)
    return "\n".join(lines), links


def msg_text(cl, peer, msg):
    """Xabar matni va havolalari: oddiy matn yoki (bo'sh bo'lsa) yangi formatdagi bloklar."""
    from telethon.tl.types import MessageEntityTextUrl, MessageMediaWebPage
    text = msg.message or ""
    links = [e.url for e in (msg.entities or []) if isinstance(e, MessageEntityTextUrl)]
    rm = getattr(msg, "rich_message", None)
    if not text and rm is not None:
        if getattr(rm, "part", False):      # qisman yuborilgan — to'liq nusxasini so'raymiz
            try:
                from telethon.tl.functions.messages import GetRichMessageRequest
                res = cl(GetRichMessageRequest(peer=peer, id=msg.id))    # messages.Messages
                for m in getattr(res, "messages", None) or []:
                    full = getattr(m, "rich_message", None)
                    if getattr(m, "id", None) == msg.id and getattr(full, "blocks", None):
                        rm = full
            except Exception as e:  # noqa — qismi bilan qanoatlanamiz
                log.info("Rich message to'liq olinmadi (%s/%s): %s", getattr(peer, "channel_id", peer), msg.id, e)
        text, more = rich_text(rm)
        links += more
    links += re.findall(r"https?://\S+", text)
    if isinstance(msg.media, MessageMediaWebPage) and getattr(msg.media.webpage, "url", None):
        links.append(msg.media.webpage.url)
    return text, links


def outlet_tk(outlet: str, tk: str) -> str:
    return f"{outlet}|{tk}"


def title_key(title: str) -> str:
    t = norm(re.sub(r"\s+[-–—|]\s+[^-–—|]{2,60}$", "", title or ""))  # " - Manba" qismini olib tashlash
    t = re.sub(r"[^\w\s]", "", t)
    return h(" ".join(t.split()[:14])) if len(t) > 15 else ""


PAYWALL = re.compile(r"Trend\s+Premium|Get\s+full\s+access\s+to\s+Premium\s+coverage|Subscriber.only", re.I)
UZ_STAT_TITLE = re.compile(r"(Uzbekistan|Узбекистан|O.zbekiston|Ўзбекистон).*(\d[\d.,]*\s*%|\$\s*\d|\d[\d.,]*\s*(M|B|bln|mln|"
                          r"млн|млрд|billion|million|trillion|tons)\b|Jan-|January)|(\d[\d.,]*\s*%|\$\d).*"
                          r"(Uzbekistan|Узбекистан)", re.I)


class Run:
    def __init__(self):
        self.kw = Matcher(yaml.safe_load((ROOT / "config/keywords.yml").read_text("utf-8")))
        self.src = yaml.safe_load((ROOT / "config/sources.yml").read_text("utf-8"))
        self.checked = load_json(STATE / "checked.json", {})          # url_hash -> ts
        self.feeds = load_json(STATE / "feeds.json", {})               # domain -> {feeds, ts}
        self.pending = load_json(STATE / "pending.json", [])
        self.meta = load_json(STATE / "meta.json", {})
        self.bootstrap = len(self.checked) == 0
        self.found_keys = set()
        self.found_path = DATA / "found.jsonl"
        if BF_SINCE:
            (DATA / BF_DIR).mkdir(parents=True, exist_ok=True)
            self.found_path = DATA / BF_DIR / ((BF_PART or "all").replace(":", "_").replace("/", "of") + ".jsonl")
        self.recent = []
        lim4 = (NOW - dt.timedelta(days=4)).isoformat()
        for fname in ["found.jsonl"] + ([] if BF_SINCE else [str(x.relative_to(DATA)) for x in sorted(DATA.glob("bf*/*.jsonl"))]):
            fp = DATA / fname
            if not fp.exists():
                continue
            for line in fp.read_text("utf-8").splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if BF_SINCE and fname == "found.jsonl":
                    # qayta ko'rishda: faqat kanalga allaqachon ketganlar "bor" hisoblanadi
                    fa = r.get("found_at") or ""
                    if fa < CHANNEL_START or r.get("kind") in ("taxminiy", "shubhali", "gemini") \
                            or "news.google." in (r.get("url") or ""):
                        continue
                    if r.get("nums") or r.get("img") or r.get("links"):
                        self.recent.append(r)
                self.found_keys.add(r.get("k"))
                if r.get("tk"):
                    self.found_keys.add(r["tk"])
                    self.found_keys.add(outlet_tk(r.get("outlet") or ver.site_key(r.get("url") or ""), r["tk"]))
                for x in r.get("xk") or []:
                    self.found_keys.add(x)
                if not BF_SINCE and (r.get("found_at") or "") >= lim4 and (r.get("nums") or r.get("img")):
                    self.recent.append(r)
        self.new_found = []
        self.tg_seen = set(self.meta.get("tg_seen", []))
        self.tg_seen_new = set()
        self.baseline_done = set(self.meta.get("baseline_done", []))
        self.baseline_new = set()
        self.msgs = load_json(STATE / "msgs.json", {})                 # k -> {mid, text, alts}
        self.alt_queue = [tuple(x) for x in self.meta.get("alt_carry", [])]  # (root_k, label, url)
        self.stats = {}   # source -> dict
        self.errors = {}

    # ------------------------------------------------------------ helpers
    def st(self, source):
        return self.stats.setdefault(source, {"links": 0, "feeds": 0, "checked": 0, "found": 0, "err": 0})

    def is_checked(self, url):
        return h(web.norm_url(url)) in self.checked

    def mark_checked(self, url):
        self.checked[h(web.norm_url(url))] = int(NOW.timestamp())

    def add_found(self, *, url, title, source, keyword, kind, snip, date, layer, img="", nums=None,
                  links=None, outlet=None, xk=None):
        nu = web.norm_url(url)
        k = h(nu)
        tk = title_key(title)
        # Bir xil sarlavha faqat SHU nashr ichida takror hisoblanadi: boshqa sayt yoki kanal
        # (masalan, qo'mita xabarini so'zma-so'z ko'chirgan kanal) — alohida chiqish.
        otk = outlet_tk(outlet or ver.site_key(url), tk) if tk else ""
        if k in self.found_keys or (otk and otk in self.found_keys):
            return False
        if web.host_of(url) in EXCLUDE_HOSTS:
            return False
        # Havoladagi sana (/2026/07/25/) eski bo'lsa — eski maqola, sahifadagi sana noto'g'ri o'qilgan
        mu = re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", url)
        if mu:
            try:
                ud = dt.datetime(int(mu.group(1)), int(mu.group(2)), int(mu.group(3)), tzinfo=TZ)
                if self.too_old(ud + dt.timedelta(hours=23)):
                    return False
                if not date or abs((date - ud).days) > 2:
                    date = ud
            except ValueError:
                pass
        if any(x in self.found_keys for x in (xk or [])):
            return False
        self.found_keys.add(k)
        for x in xk or []:
            self.found_keys.add(x)
        if tk:
            self.found_keys.add(tk)
            self.found_keys.add(otk)
        rec = {
            "k": k, "tk": tk, "url": url, "title": title, "source": source,
            "keyword": keyword, "kind": kind, "snippet": snip, "layer": layer,
            "date": date.astimezone(TZ).isoformat() if date else None,
            "found_at": NOW.isoformat(timespec="seconds"),
            "lang": ver.lang_label(url, title), "img": img or "", "nums": nums or [],
            "links": [web.norm_url(x) for x in (links or [])][:6],
            "outlet": outlet or ver.site_key(url),
        }
        if getattr(kind, "why", None):
            rec["why"] = kind.why
        if xk:
            rec["xk"] = list(xk)
        if layer == "Telegram":
            rec["lang"] = "tg"
        # Shu nashrning boshqa tildagi versiyasi yoki o'z Telegram kanalidagi posti oldin topilganmi?
        if "news.google." not in url:
            for other in self.new_found + self.recent:
                other.setdefault("outlet", ver.site_key(other["url"]))
                if other["k"] != k and ver.same_story(rec, other):
                    root = other.get("alt_of") or other["k"]
                    rec["alt_of"] = root
                    self.alt_queue.append((root, rec["lang"], url))
                    break
        self.new_found.append(rec)
        if BF_SINCE:
            with self.found_path.open("a", encoding="utf-8") as f:   # darhol yoziladi — to'xtab qolsa ham saqlanadi
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if not rec.get("alt_of"):
            self.pending.append(rec)
        self.st(source)["found"] += 1
        log.info("TOPILDI [%s] %s — %s%s", source, keyword, title[:90],
                 "  (boshqa til versiyasi)" if rec.get("alt_of") else "")
        return True

    def too_old(self, date):
        if BF_SINCE and date:
            return date < BF_SINCE
        return bool(date) and (NOW - date).days > MAX_AGE_DAYS

    # ------------------------------------------------------------ 1-qatlam: qidiruv
    def google_url(self, q, lang, window=None):
        regions = {"uz": ("uz", "UZ", "UZ:uz"), "ru": ("ru", "RU", "RU:ru"), "en": ("en-US", "US", "US:en"),
                   "tr": ("tr", "TR", "TR:tr"), "az": ("az", "AZ", "AZ:az"), "kk": ("kk", "KZ", "KZ:kk"),
                   "ky": ("ky", "KG", "KG:ky"), "tg": ("tg", "TJ", "TJ:tg"), "fr": ("fr", "FR", "FR:fr"),
                   "de": ("de", "DE", "DE:de"), "es": ("es", "ES", "ES:es"), "ar": ("ar", "AE", "AE:ar"),
                   "fa": ("fa", "IR", "IR:fa"), "zh": ("zh-CN", "CN", "CN:zh-Hans"), "ko": ("ko", "KR", "KR:ko"),
                   "ja": ("ja", "JP", "JP:ja")}
        hl, gl, ceid = regions.get(lang, ("en-US", "US", "US:en"))
        return ("https://news.google.com/rss/search?" +
                up.urlencode({"q": f"{q} after:{window[0]} before:{window[1]}" if window else f"{q} when:3d",
                              "hl": hl, "gl": gl, "ceid": ceid}))

    def bing_url(self, q, mkt):
        return "https://www.bing.com/news/search?" + up.urlencode({"q": q, "format": "rss", "mkt": mkt,
                                                                 "qft": 'sortbydate="1"'})

    def google_layer(self):
        """Google News — ketma-ket, oraliq bilan (aks holda 429 qaytaradi)."""
        s = self.st("google news")
        self.google_hits = []
        windows = [None]
        if BF_SINCE:
            windows, a = [], BF_SINCE.date()
            while a <= NOW.date():
                b = a + dt.timedelta(days=4)
                windows.append((a.isoformat(), b.isoformat()))
                a = b - dt.timedelta(days=1)
        jobs = [(it, w) for it in self.src["search"].get("google_news", []) for w in windows]
        for it, w in jobs:
            q = it["q"]
            url = self.google_url(q, it.get("lang", "en"), w)
            text = None
            for attempt in range(3):
                try:
                    _, text = web.fetch(url, 20)
                    break
                except Exception as e:  # noqa
                    if "429" in str(e) and attempt < 2:
                        time.sleep(15 * (attempt + 1))
                        continue
                    s["err"] += 1
                    self.errors[f"google: {q}"] = str(e)[:150]
                    break
            time.sleep(2.0)
            if text is None:
                continue
            fp = feedparser.parse(text)
            s["links"] += len(fp.entries)
            for e in fp.entries:
                title = html.unescape(e.get("title", ""))
                date = None
                if e.get("published_parsed"):
                    date = dt.datetime(*e.published_parsed[:6], tzinfo=dt.timezone.utc)
                if self.too_old(date):
                    continue
                src_name = (e.get("source") or {}).get("title") or "Google News"
                src_href = (e.get("source") or {}).get("href") or ""
                if web.host_of(src_href) in EXCLUDE_HOSTS:
                    continue
                desc = BeautifulText(e.get("summary", ""))
                for base in (title, desc):
                    mm = self.kw.match(base, title=title)
                    if mm:
                        self.google_hits.append(dict(url=e.get("link"), title=title, source=src_name,
                                                     keyword=mm[1], kind=mm[0],
                                                     snip=snippet(base, mm[2], mm[3]), date=date,
                                                     layer="Google News", host=web.host_of(src_href)))
                        break

    def bing_layer(self):
        """Bing News — haqiqiy havola beradi, maqola to'liq matni tekshiriladi."""
        s = self.st("bing news")
        out = []
        for it in self.src["search"].get("bing_news", []):
            q = it["q"]
            try:
                _, text = web.fetch(self.bing_url(q, it.get("mkt", "en-US")), 20)
            except Exception as e:  # noqa
                s["err"] += 1
                self.errors[f"bing: {q}"] = str(e)[:150]
                continue
            fp = feedparser.parse(text)
            s["links"] += len(fp.entries)
            for e in fp.entries:
                link = e.get("link", "")
                qs = up.parse_qs(up.urlsplit(link).query)
                real = qs.get("url", [link])[0]
                date = None
                if e.get("published_parsed"):
                    date = dt.datetime(*e.published_parsed[:6], tzinfo=dt.timezone.utc)
                if self.too_old(date) or web.host_of(real) in EXCLUDE_HOSTS or self.is_checked(real):
                    continue
                out.append({"url": real, "title": html.unescape(e.get("title", "")), "date": date,
                            "source": web.host_of(real), "layer": "Bing News",
                            "desc": BeautifulText(e.get("summary", ""))})
            time.sleep(0.5)
        return out

    # ------------------------------------------------------------ 2-3-qatlam: saytlar
    def _try(self, url, timeout=15):
        try:
            return web.fetch(url, timeout)
        except Exception as e:  # noqa
            return e

    def site_scan(self, site):
        """Bitta sayt: sahifalar + RSS + (kerak bo'lsa) sitemap -> tekshirilmagan maqolalar."""
        domain = site["domain"]
        s = self.st(domain)
        cands = {}
        feeds_found = set()
        cache = self.feeds.get(domain, {})
        page_urls = [f"https://{domain}{p}" for p in site.get("pages", ["/"])]
        probe = not cache or NOW.timestamp() - cache.get("ts", 0) > 7 * 86400
        feed_urls = set(cache.get("feeds", []))
        if probe:
            feed_urls |= {f"https://{domain}{p}" for p in
                          ("/rss", "/feed", "/rss.xml", "/feed.xml", "/ru/rss", "/uz/rss", "/oz/rss")}
        # sahifalar va RSS bir vaqtda
        futs = {self.fetch_pool.submit(self._try, u): ("page", u) for u in page_urls}
        futs.update({self.fetch_pool.submit(self._try, u, 12): ("feed", u) for u in feed_urls})
        good_feeds = []
        page_ok = 0
        for f in cf.as_completed(futs):
            kind, u = futs[f]
            res = f.result()
            if isinstance(res, Exception):
                if kind == "page":
                    s["err"] += 1
                    self.errors[u] = str(res)[:150]
                continue
            final, text = res
            if kind == "page":
                page_ok += 1
                links, feeds = web.extract_links(text, final, domain, bool(site.get("qisqa_slug")))
                feeds_found.update(x for x in feeds if "comment" not in x.lower())
                for lu, anchor in links:
                    cands.setdefault(web.norm_url(lu), {"url": lu, "title": anchor, "date": None})
            else:
                n = self._take_feed(text, domain, cands)
                if n:
                    good_feeds.append(u)
        # sahifada topilgan, lekin hali ko'rilmagan RSS
        extra = [u for u in feeds_found if u not in feed_urls][:4]
        for u in extra:
            res = self._try(u, 12)
            if not isinstance(res, Exception) and self._take_feed(res[1], domain, cands):
                good_feeds.append(u)
        if probe or good_feeds:
            self.feeds[domain] = {"feeds": sorted(set(good_feeds) | (set(cache.get("feeds", [])) if not probe else set())),
                                  "ts": int(NOW.timestamp()) if probe else cache.get("ts", 0),
                                  "sitemaps": cache.get("sitemaps")}
        # Havolalar kam bo'lsa (JS sayt yoki bloklangan sahifa) — sitemap
        if len(cands) < 15 or BF_SINCE:
            self._take_sitemaps(domain, cands)
        s["feeds"] = len(good_feeds)
        s["links"] = len(cands)
        if page_ok == 0 and not cands:
            return []
        new = [(nu, c) for nu, c in cands.items() if h(nu) not in self.checked]
        baseline = domain not in self.baseline_done and not BF_SINCE
        if baseline:
            # Saytni birinchi ko'rish: sanasi noma'lum havolalar (bosh sahifadagi eski "mashhur"
            # maqolalar, sitemap'dagi eski sahifalar) tarix deb belgilanadi va yuborilmaydi.
            # Keyin paydo bo'lgan har bir yangi havola — yangi maqola.
            for nu, c in new:
                if c.get("date") is None:
                    self.checked[h(nu)] = int(NOW.timestamp())
            new = [(nu, c) for nu, c in new if c.get("date") is not None]
            self.baseline_new.add(domain)
        new = [c for nu, c in new]
        new.sort(key=lambda c: (not self.kw.match(c.get("title", "")), c.get("date") is None))
        lim = 4000 if BF_SINCE else self.src.get("max_new_articles_per_site", 40)
        out = []
        for c in new[:lim]:
            c["source"] = domain
            c["layer"] = "sayt"
            c["baseline"] = baseline
            out.append(c)
        return out

    def _take_feed(self, text, domain, cands):
        fp = feedparser.parse(text)
        n = 0
        for e in fp.entries[:80]:
            link = e.get("link")
            if not link or not web.same_site(link, domain):
                continue
            n += 1
            date = None
            if e.get("published_parsed"):
                date = dt.datetime(*e.published_parsed[:6], tzinfo=dt.timezone.utc)
            if self.too_old(date):
                continue
            cands[web.norm_url(link)] = {"url": link, "title": html.unescape(e.get("title", "")),
                                         "date": date, "desc": BeautifulText(e.get("summary", ""))}
        return n

    def _take_sitemaps(self, domain, cands):
        cache = self.feeds.setdefault(domain, {"feeds": [], "ts": int(NOW.timestamp())})
        roots = cache.get("sitemaps")
        if roots is None:
            roots = []
            res = self._try(f"https://{domain}/robots.txt", 10)
            if not isinstance(res, Exception):
                roots = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", res[1])[:4]
            if not roots:
                roots = [f"https://{domain}/sitemap.xml", f"https://{domain}/news-sitemap.xml",
                         f"https://{domain}/sitemap-news.xml"]
            cache["sitemaps"] = roots
        good_roots = []
        for root in roots:
            res = self._try(root, 15)
            if isinstance(res, Exception):
                continue
            kind, items = web.parse_sitemap(res[1])
            if not items:
                continue
            good_roots.append(root)
            if kind == "index":
                items.sort(key=lambda x: (x[1] is not None, x[1] or NOW, x[0]), reverse=True)
                nch = 6 if BF_SINCE else 2
                children = [x[0] for x in items if "news" in x[0].lower()][:nch] or [x[0] for x in items[:nch]]
                for ch in children:
                    r2 = self._try(ch, 15)
                    if isinstance(r2, Exception):
                        continue
                    k2, urls = web.parse_sitemap(r2[1])
                    if k2 == "urlset":
                        self._add_sitemap_urls(urls, domain, cands)
            else:
                self._add_sitemap_urls(items, domain, cands)
        if good_roots:
            cache["sitemaps"] = good_roots

    def _add_sitemap_urls(self, urls, domain, cands):
        recent = [u for u in urls if u[1] and (NOW - u[1]).days <= MAX_AGE_DAYS]
        if not recent:
            recent = urls[-60:]  # sanasiz sitemap: oxirgilari
        for loc, lm, title in recent[:(5000 if BF_SINCE else 150)]:
            if web.same_site(loc, domain) and web.looks_like_article(loc):
                cands.setdefault(web.norm_url(loc), {"url": loc, "title": title, "date": lm})

    def _tg_handle(self, c, p, ai_chans, out, s):
        """Bitta Telegram posti: kalit so'zlar, topilsa — natijaga; topilmasa va Gemini kanali bo'lsa — navbatga."""
        url = f"https://t.me/{p['post']}"
        if self.is_checked(url):
            return
        self.mark_checked(url)
        s["checked"] += 1
        first = tg_title(p["text"])
        m = self.kw.match(p["text"], title=first, trusted=True, local=True) if p["text"] else None
        if not m and c in ai_chans and ai.available():
            self.ai_queue.append({"c": c, "url": url, "text": p["text"], "img": p.get("img"),
                                  "date": p["date"].isoformat() if p["date"] else None,
                                  "links": p.get("links") or []})
        if m:
            rec = dict(url=url, title=first[:150], source=f"t.me/{c}", keyword=m[1], kind=m[0],
                       snip=snippet(p["text"], m[2], m[3]), date=p["date"], layer="Telegram",
                       nums=ver.numbers(p["text"][:1500]), links=p.get("links") or [],
                       outlet=self.tg_outlet(c))
            if BF_SINCE:
                self.add_found(**rec)      # qayta ko'rishda darhol yoziladi
            else:
                out.append(rec)

    def tg_fill_unsupported(self, ai_chans, out):
        """Veb-sahifada ko'rinmaydigan (yangi formatdagi) postlar — Telegram API (userbot) orqali o'qiladi.
        Faqat ochiq kanallar va faqat o'qish; alohida sessiya (TG_SESSION_MONITOR) — gazeta sessiyasi emas."""
        pend = {c: sorted(set(ids)) for c, ids in self.tg_unsupported.items() if ids}
        total = sum(len(v) for v in pend.values())
        day = NOW.strftime("%Y-%m-%d")
        st = self.meta.get("tg_yangi") or {}
        if st.get("day") != day:
            st = {"day": day, "oqildi": 0, "miss": []}
        self.meta["tg_yangi"] = st
        miss = set(st.get("miss") or [])
        orq = self._orqaga_pending()
        if not total and not orq:
            return
        s = self.st("telegram-api")
        s["feeds"] = total
        sess, api_id, api_hash = (os.environ.get(k) for k in ("TG_SESSION_MONITOR", "TG_API_ID", "TG_API_HASH"))
        flood_until = self.meta.get("tg_flood_until", 0)
        if NOW.timestamp() < flood_until:
            st["miss"] = sorted(miss | {f"{c}/{i}" for c, ids in pend.items() for i in ids})[-3000:]
            log.info("Telegram API: FloodWait tugashini kutyapmiz (%s gacha)",
                     dt.datetime.fromtimestamp(flood_until, TZ).strftime("%H:%M"))
            return
        if BF_SINCE or not (sess and api_id and api_hash):
            st["miss"] = sorted(miss | {f"{c}/{i}" for c, ids in pend.items() for i in ids})[-3000:]
            log.info("Yangi formatdagi %d ta post o'qilmadi (TG_SESSION_MONITOR yo'q)", total)
            return
        try:
            from telethon.sync import TelegramClient
            from telethon.sessions import StringSession
            from telethon.errors import FloodWaitError
            from telethon.tl.types import MessageEntityTextUrl, MessageMediaWebPage
        except ImportError:
            self.errors["telegram-api"] = "telethon o'rnatilmagan"
            st["miss"] = sorted(miss | {f"{c}/{i}" for c, ids in pend.items() for i in ids})[-3000:]
            return
        logging.getLogger("telethon").setLevel(logging.WARNING)
        got, done, cl, empty = 0, set(), None, 0
        # Telegram qatlami parallel oqimda (ThreadPoolExecutor) ishlaydi — Telethon'ga shu oqimning o'z
        # event loop'i kerak ("There is no current event loop in thread ..." xatosi, 30.11)
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            # noto'g'ri satr (ValueError) ham shu yerda ushlanadi — tekshiruvning qolgan qismi to'xtamaydi
            cl = TelegramClient(StringSession(sess.strip()), int(api_id), api_hash, receive_updates=False,
                                flood_sleep_threshold=10)
            cl.connect()
            if not cl.is_user_authorized():
                raise RuntimeError("TG_SESSION_MONITOR yaroqsiz (akkauntdan chiqilgan?)")
            # yangi kanal nomini aniqlash (ResolveUsername) akkaunt bo'yicha cheklangan va gazeta bilan umumiy —
            # har tekshiruvda ko'pi bilan 5 ta (30.11: 25 tadan qilinganda gazeta 2,3 soat to'xtadi)
            self._tg_budget = {"resolve": 25}
            for c, ids in list(pend.items())[:80]:
                try:
                    peer = self._tg_peer(cl, c)
                    if peer is None:
                        continue      # bu safar kanal nomini aniqlash navbati yetmadi — keyingi tekshiruvda
                    msgs = cl.get_messages(peer, ids=ids[:50])
                except FloodWaitError as e:
                    self._tg_flood(e.seconds)
                    break
                except Exception as e:  # noqa — bitta kanal xatosi qolganlarini to'xtatmasin
                    s["err"] += 1
                    self.errors[f"telegram-api/{c}"] = repr(e)[:120]
                    continue
                for i, msg in zip(ids[:50], msgs):
                    done.add(f"{c}/{i}")
                    if not msg:       # o'chirilgan post
                        self.mark_checked(f"https://t.me/{c}/{i}")
                        continue
                    text, links = msg_text(cl, peer, msg)
                    p = {"post": f"{c}/{msg.id}", "text": text, "links": links, "img": None, "date": msg.date}
                    got += 1
                    empty += not text
                    if text:
                        self._tg_handle(c, p, ai_chans, out, s)
                    else:
                        self.mark_checked(f"https://t.me/{p['post']}")
            # jonli postlardan keyin — orqaga ro'yxatidan navbatdagi qism
            if not getattr(self, "tg_flooded", False):
                self._orqaga_fetch(cl, orq, FloodWaitError, MessageEntityTextUrl, MessageMediaWebPage)
        except Exception as e:  # noqa
            self.errors["telegram-api"] = repr(e)[:150]
        finally:
            err = self.errors.get("telegram-api")
            if err and st.get("warned") != day:   # sessiya/cheklov xatosi — kuniga bir marta egasiga
                tg = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID"))
                if tg.send("⚠️ Yangi formatdagi Telegram postlarini o'qib bo'lmadi: " + html.escape(err), preview=False):
                    st["warned"] = day
            try:
                if cl is not None:
                    cl.disconnect()
            except Exception:  # noqa
                pass
            try:
                loop.close()
            except Exception:  # noqa
                pass
            asyncio.set_event_loop(None)
        st["oqildi"] = st.get("oqildi", 0) + got
        rest = {f"{c}/{i}" for c, ids in pend.items() for i in ids} - done
        st["miss"] = sorted((miss - done) | rest)[-3000:]
        log.info("Yangi formatdagi postlar: %d ta, Telegram API orqali o'qildi %d (matnsiz %d)", total, got, empty)

    # 30.11: akkauntning ResolveUsername cheklovi gazetani to'xtatdi — gazeta o'z kanal manzilini saqlab olguncha
    # (ertalabgacha) monitoring yangi kanal nomlarini aniqlamaydi, faqat saqlangan manzillardan foydalanadi
    RESOLVE_FROM = 0   # 30.11 21:15: egasi — "tezlashtir, gazeta juda zarur emas"

    def _tg_peer(self, cl, c):
        """Kanalning (id, access_hash) jufti meta'da saqlanadi: har safar nomini qayta aniqlash
        (ResolveUsername) Telegram'da qattiq cheklangan — FloodWait'ning asosiy sababi (30.11)."""
        from telethon.tl.types import InputPeerChannel
        peers = self.meta.setdefault("tg_peers", {})
        if c in peers:
            return InputPeerChannel(*peers[c])
        if (self._tg_budget.get("resolve", 0) <= 0 or NOW.timestamp() < self.RESOLVE_FROM
                or NOW.timestamp() < self.meta.get("tg_resolve_pause", 0)):
            return None
        self._tg_budget["resolve"] -= 1
        from telethon.errors import FloodWaitError
        try:
            ent = cl.get_input_entity(c)
        except FloodWaitError as e:
            # cheklov faqat nom aniqlashga: saqlangan kanallar o'qilishda davom etadi
            self.meta["tg_resolve_pause"] = int(NOW.timestamp()) + int(e.seconds) + 60
            self._tg_budget["resolve"] = 0
            log.warning("Telegram: kanal nomini aniqlash cheklandi (%s s) — saqlangan kanallar bilan davom", e.seconds)
            return None
        if isinstance(ent, InputPeerChannel):
            peers[c] = [ent.channel_id, ent.access_hash]
        return ent

    def _tg_flood(self, seconds):
        """FloodWait: shu vaqt o'tguncha Telegram API'ga murojaat qilinmaydi (postlar keyin o'qiladi)."""
        self.meta["tg_flood_until"] = int(NOW.timestamp()) + int(seconds) + 30
        if seconds > 600:   # uzoq cheklov: bir sutka yangi kanal nomlari aniqlanmaydi (gazetaga ham ta'sir qiladi)
            self.meta["tg_resolve_pause"] = int(NOW.timestamp()) + 86400
        self.tg_flooded = True
        log.warning("Telegram API: FloodWait %s s", seconds)
        if seconds > 3600:   # uzoq cheklov — egasiga xabar
            self.errors["telegram-api"] = f"Telegram {int(seconds) // 3600} soatga cheklov qo'ydi (FloodWait)"

    def _orqaga_pending(self):
        """Orqaga ro'yxatidan hali o'qilmagan ~300 ta post: {kanal: [id, ...]}."""
        if BF_SINCE or not ORQAGA_Q.exists():
            return {}
        try:
            q = json.loads(ORQAGA_Q.read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
        done = set(ORQAGA_DONE.read_text("utf-8").split()) if ORQAGA_DONE.exists() else set()
        pend, n = {}, 0
        for c, items in sorted((q.get("ids") or {}).items()):
            ids = [int(i) for i, _ in items if f"{c}/{int(i)}" not in done]
            if ids:
                pend[c] = ids[:ORQAGA_PER_RUN - n]
                n += len(pend[c])
            if n >= ORQAGA_PER_RUN:
                break
        return pend

    def _orqaga_fetch(self, cl, orq, FloodWaitError, MessageEntityTextUrl, MessageMediaWebPage):
        """Orqaga postlarini o'qish: topilganlari data/bf/tg_yangi.jsonl ga (kanalga emas — egasi ko'rib,
        tasdiqlagandan keyin, takrorlar olib tashlanib yuboriladi)."""
        if not orq:
            return
        ORQAGA_OUT.parent.mkdir(exist_ok=True)
        cnt = {"read": 0, "empty": 0, "found": 0}
        try:
            self._orqaga_loop(cl, orq, cnt, FloodWaitError, MessageEntityTextUrl, MessageMediaWebPage)
        finally:
            log.info("Orqaga (yangi format, 1-noyabrdan): %d ta post o'qildi (matnsiz %d), %d ta topilma%s",
                     cnt["read"], cnt["empty"], cnt["found"],
                     " — FloodWait, keyingi tekshiruvda davom etadi" if getattr(self, "tg_flooded", False) else "")

    def _orqaga_loop(self, cl, orq, cnt, FloodWaitError, MessageEntityTextUrl, MessageMediaWebPage):
        for c, ids in orq.items():
            for j in range(0, len(ids), 100):
                part = ids[j:j + 100]
                if getattr(self, "tg_flooded", False):
                    return
                try:
                    peer = self._tg_peer(cl, c)
                    if peer is None:
                        break
                    msgs = cl.get_messages(peer, ids=part)
                except FloodWaitError as e:
                    self._tg_flood(e.seconds)
                    return
                except Exception as e:  # noqa
                    self.errors[f"telegram-api/{c}"] = repr(e)[:120]
                    break
                recs = []
                for i, msg in zip(part, msgs):
                    cnt["read"] += 1
                    text, links = msg_text(cl, peer, msg) if msg else ("", [])
                    if not text:
                        cnt["empty"] += 1
                        continue
                    first = tg_title(text)
                    m = self.kw.match(text, title=first, trusted=True, local=True)
                    if not m:
                        continue
                    url = f"https://t.me/{c}/{i}"
                    recs.append({
                        "k": h(web.norm_url(url)), "tk": title_key(first), "url": url, "title": first[:150],
                        "source": f"t.me/{c}", "keyword": m[1], "kind": m[0], "snippet": snippet(text, m[2], m[3]),
                        "layer": "Telegram", "date": msg.date.astimezone(TZ).isoformat(),
                        "found_at": NOW.isoformat(timespec="seconds"), "lang": "tg", "img": "",
                        "nums": ver.numbers(text[:1500]), "links": [web.norm_url(x) for x in links][:6],
                        "outlet": self.tg_outlet(c), "orqaga": "tg_yangi"})
                    if getattr(m[0], "why", None):
                        recs[-1]["why"] = m[0].why
                if recs:
                    with ORQAGA_OUT.open("a", encoding="utf-8") as f:
                        for r in recs:
                            f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    cnt["found"] += len(recs)
                with ORQAGA_DONE.open("a", encoding="utf-8") as f:
                    f.write("".join(f"{c}/{i}\n" for i in part))

    def telegram_layer(self):
        """Ochiq Telegram kanallari (t.me/s/<kanal> — login shart emas)."""
        norm_c = lambda lst: [c.strip().lstrip("@").lower() for c in (lst or [])]
        chans = norm_c(self.src.get("telegram_channels"))
        filtered = set(norm_c(self.src.get("telegram_channels_filtered"))) - set(chans)
        min_subs = int(self.src.get("telegram_channels_min_subscribers", 0) or 0)
        subs = self.meta.setdefault("tg_subs", {})
        # filtrlanadigan kanallar: obunachisi ma'lum va kam bo'lsa — o'tkazamiz
        # (har 50-ishga tushishda soni qayta tekshiriladi)
        recheck = self.meta.get("run_no", 0) % 50 == 0
        chans += sorted(filtered)
        # 5000+ obunachi talabi hamma kanallarga (asosiy ro'yxatga ham) qo'llanadi
        always = set(norm_c(self.src.get("telegram_channels_min_istisno")))
        small = {c for c in chans if c in subs and subs[c] is not None and subs[c] < min_subs and not recheck
                 and c not in always}
        chans = [c for c in chans if c not in small]
        chans = [c for c in chans if c not in EXCLUDE_TG]
        if getattr(self, "tg_shard", None):
            i, n = self.tg_shard
            chans = [c for j, c in enumerate(chans) if j % n == i]
        ai_chans = set(norm_c(self.src.get("telegram_channels_ai")))
        self.ai_queue = []
        self.tg_unsupported = {}
        s = self.st("telegram")
        s["feeds"] = len(chans)
        out = []
        futs = {self.fetch_pool.submit(self._try, f"https://t.me/s/{c}", 15): c for c in chans}
        for f in cf.as_completed(futs):
            c = futs[f]
            res = f.result()
            if isinstance(res, Exception):
                s["err"] += 1
                self.errors[f"t.me/{c}"] = str(res)[:120]
                continue
            n_subs = web.tg_subscribers(res[1])
            subs[c] = n_subs
            if n_subs is not None and n_subs < min_subs and c not in always:
                continue
            posts = web.parse_tg(res[1])
            # Faol kanal: sahifadagi postlarning hammasi yangi bo'lsa, orada qolib ketganlari bor —
            # oldingi sahifalarni ham o'qiymiz (ko'pi bilan 4 sahifa, 36 soat ichida).
            win = (NOW - BF_SINCE).total_seconds() if BF_SINCE else 36 * 3600
            if c in self.tg_seen or BF_SINCE:
                page = posts
                for _ in range(400 if BF_SINCE else 4):
                    fresh = [p for p in page if p["date"] and (NOW - p["date"]).total_seconds() <= win]
                    if not page or len(fresh) < len(page) or any(self.is_checked(f"https://t.me/{p['post']}") for p in page):
                        break
                    try:
                        before = min(int(p["post"].rsplit("/", 1)[1]) for p in page)
                    except ValueError:
                        break
                    r2 = self._try(f"https://t.me/s/{c}?before={before}", 15)
                    if isinstance(r2, Exception):
                        break
                    page = web.parse_tg(r2[1])
                    posts = page + posts
            self.tg_seen_new.add(c)
            # kanal qaysi saytniki: postlardagi havolalar bo'yicha o'rganamiz
            lk = self.meta.setdefault("tg_links", {}).setdefault(c, {})
            for p in posts:
                for u in p.get("links") or []:
                    d = ver.site_key(u)
                    if d and not d.startswith("t.me") and "." in d:   # kanal/taklif havolalari sayt emas
                        lk[d] = lk.get(d, 0) + 1
            if len(lk) > 30:
                self.meta["tg_links"][c] = dict(sorted(lk.items(), key=lambda x: -x[1])[:30])
            s["links"] += len(posts)
            for p in posts:
                if p["date"] and (NOW - p["date"]).total_seconds() > win:
                    continue  # Telegram'da faqat oxirgi 36 soat (qayta ko'rishda — boshlang'ich sanadan)
                if p.get("unsupported"):
                    if not self.is_checked(f"https://t.me/{p['post']}"):
                        self.tg_unsupported.setdefault(c, []).append(int(p["post"].rsplit("/", 1)[1]))
                    continue
                if not (p["text"] or (c in ai_chans and p.get("img"))):
                    continue
                self._tg_handle(c, p, ai_chans, out, s)
        self.tg_fill_unsupported(ai_chans, out)
        if BF_SINCE:
            self.ai_process(budget=3600, limit=10000)
        kept = sum(1 for c in filtered if (subs.get(c) or 0) >= min_subs)
        log.info("Telegram: %d ta kanal; statistikaoav ro'yxatidan %d/%d tasi %d+ obunachili",
                 len(chans), kept, len(filtered), min_subs)
        return out

    def ai_process(self, budget=90, limit=20):
        """Gemini tekshiruvi — asosiy monitoringdan alohida: vaqt va soni cheklangan, xato bo'lsa
        navbatda qoladi (keyingi safar qayta uriniladi), boshqa qatlamlarga ta'sir qilmaydi."""
        queue = self.meta.get("ai_pending", []) + getattr(self, "ai_queue", [])
        self.ai_queue = []
        if not queue or not ai.available():
            self.meta["ai_pending"] = queue[-150:]
            return
        t0 = time.monotonic()
        rest, fails = [], 0
        for i, q in enumerate(queue):
            # ketma-ket 2 ta xato — Gemini band yoki kvota tugagan: qolganini keyingi safarga qoldiramiz
            if i >= limit or time.monotonic() - t0 > budget or fails >= 2:
                rest.append(q)
                continue
            try:
                res = ai.check_post(q["text"], q.get("img"), session=web.session())
            except Exception as e:  # noqa
                res = None
                self.errors["gemini"] = repr(e)[:150]
            self.st("gemini")["checked"] += 1
            if res is None:
                self.st("gemini")["err"] += 1
                fails += 1
                q["tries"] = q.get("tries", 0) + 1
                if q["tries"] < 12:
                    rest.append(q)
                continue
            fails = 0
            ok, reason, ev = res
            if not ok:
                continue
            self.st("gemini")["found"] += 1
            date = dt.datetime.fromisoformat(q["date"]) if q.get("date") else None
            first = (tg_title(q["text"]) or ev or "Rasm")[:150]
            added = self.add_found(url=q["url"], title=first, source=f"t.me/{q['c']}", keyword="AI: " + reason[:60],
                                   kind="gemini", snip=html.escape(ev or reason), date=date, layer="Telegram",
                                   nums=ver.numbers((q["text"] or "")[:1500]), links=q.get("links") or [],
                                   outlet=self.tg_outlet(q["c"]))
            if added:      # Gemini topgani kanalga emas, faqat egasiga boradi (problem_reason: "gemini")
                self.new_found[-1]["ai_reason"] = reason
        self.meta["ai_pending"] = rest[-150:]
        if queue:
            log.info("Gemini: %d ta post tekshirildi, navbatda %d", len(queue) - len(rest), len(rest))

    def _news_site(self, d):
        return d in self.site_domains and not (d == "stat.uz" or d.endswith(".stat.uz"))

    def tg_outlet(self, chan):
        """Kanal biror saytning rasmiy kanali bo'lsa — o'sha sayt domeni, aks holda t.me/<kanal>.
        Domen til subdomenisiz qaytadi (oz.inform.kz -> inform.kz), sayt yozuvlari bilan bir xil bo'lishi uchun."""
        key = lambda d: ver.site_key("https://" + d)
        # Egasi aniq ko'rsatilgan kanallar (sources.yml: telegram_kanal_nashr)
        fixed = {str(k).strip().lstrip("@").lower(): str(v).strip().lower()
                 for k, v in ((getattr(self, "src", None) or {}).get("telegram_kanal_nashr") or {}).items()}
        if chan.lower() in fixed:
            return key(fixed[chan.lower()])
        lk = {d: n for d, n in self.meta.get("tg_links", {}).get(chan, {}).items() if not d.startswith("t.me")}
        tot = sum(lk.values())
        if lk and tot >= 5:
            d, n = max(lk.items(), key=lambda x: x[1])
            # faqat ro'yxatdagi yangilik sayti; qo'mita saytlari (census.stat.uz, stat.uz ...), instagram,
            # facebook kabilar kanal egasi emas — aks holda turli kanallar bitta nashr bo'lib qoladi
            if n / tot >= 0.7 and self._news_site(d):
                return key(d)
        # nomidan, faqat aniq mos kelsa: kursivuz -> kursiv.media, zamonuz -> zamon.uz
        # ("daryouz_dunyo_yangiliklar" kabi boshqa kanallar mos kelmaydi)
        name = re.sub(r"[^a-z0-9]", "", chan.lower())
        for d in self.site_domains:
            if not self._news_site(d):
                continue
            parts = d.split(".")
            stem = parts[1] if parts[0] in ("uz", "oz", "ru", "en") and len(parts) > 2 else parts[0]
            stem = re.sub(r"[^a-z0-9]", "", stem)
            if len(stem) >= 4 and re.fullmatch(stem + r"(uz|ru|uzb|en|eng|official|news|media|rasmiy)?", name):
                return key(d)
        return f"t.me/{chan}"

    def check_article(self, c):
        """Maqolani ochib, to'liq matnda qidiradi."""
        try:
            final, text = web.fetch(c["url"], 15)
        except Exception as e:  # noqa
            return c, None, str(e)[:150]
        try:
            art = web.extract_article(text)
        except Exception as e:  # noqa
            return c, None, "parse: " + str(e)[:120]
        art["final"] = final
        return c, art, None

    def handle_article(self, c, art):
        self.mark_checked(c["url"])
        if art.get("final"):
            self.mark_checked(art["final"])
        title = art["title"] or c.get("title") or ""
        date = art["date"] or c.get("date")
        if self.too_old(date):
            return
        if date is None and c.get("baseline"):
            return
        full = "\n".join(x for x in (title, art.get("desc") or c.get("desc") or "", art["text"]) if x)
        trusted = c["source"].endswith(".uz") or c["source"] in self.site_domains
        m = self.kw.match(full, title=title, trusted=trusted, local=c["source"].endswith(".uz"))
        if not m and PAYWALL.search(art["text"] or "") and UZ_STAT_TITLE.search(title):
            # Yopiq (pullik) maqola: matni ko'rinmaydi, lekin sarlavhasi O'zbekiston statistikasi haqida —
            # qo'mita ma'lumoti bo'lishi mumkin, lichkaga "ikkilanadigan" bo'lib boradi.
            m = (Kind("shubhali", "Yopiq (pullik) maqola, sarlavhada statistika — matnni ko'rib, tekshiring"),
                 "yopiq maqola (pullik), sarlavha: statistika", 0, len(title))
        if m:
            kind, kwd, a, b = m
            self.add_found(url=art.get("final") or c["url"], title=title, source=c["source"], keyword=kwd,
                           kind=kind, snip=snippet(full, a, b), date=date, layer=c["layer"],
                           img=ver.image_key(art.get("image") or ""), links=[art.get("final") or c["url"], c["url"]],
                           nums=ver.numbers(title + " " + (art.get("desc") or "") + " " + art["text"][:1500]))

    # ------------------------------------------------------------ run
    def run(self):
        # Tezlik: kunduzi (07–24) 30 daqiqada, kechasi soatda bir marta.
        # Budilnik yoki GitHub jadvali tez-tezroq chaqirsa ham, ortiqcha ishga tushish o'tkaziladi.
        gap = (55 if NOW.hour < 7 else 25) * 60
        last = self.meta.get("last_run_ts", 0)
        if not BF_SINCE and os.environ.get("FORCE_RUN") != "1" and NOW.timestamp() - last < gap:
            log.info("Oxirgi tekshiruvdan %d daqiqa o'tdi — bu safar o'tkazildi.", (NOW.timestamp() - last) // 60)
            return
        log.info("Boshlandi. bootstrap=%s, tekshirilgan=%d, navbatda=%d", self.bootstrap, len(self.checked),
                 len(self.pending))
        sites = [s for s in self.src.get("sites", []) if s.get("enabled", True)]
        self.site_domains = {s["domain"] for s in sites}
        # Sayt va o'z Telegram kanali bir xabarni bersa — kanal posti yuboriladigan nashrlar (sources.yml)
        self.tg_prefer = {d.strip().lower() for d in (self.src.get("telegram_ustun") or [])}
        # Ketma-ket 3 marta ochilmagan saytlar har 6-ishga tushishda bir tekshiriladi (vaqtni tejash)
        fails = self.meta.setdefault("fails", {})
        run_no = self.meta.get("run_no", 0) + 1
        self.meta["run_no"] = run_no
        skipped = [] if BF_SINCE else [x["domain"] for x in sites if fails.get(x["domain"], 0) >= 3 and run_no % 6]
        sites = [x for x in sites if x["domain"] not in skipped]
        if skipped:
            log.info("Vaqtincha o'tkazildi (ochilmayotgan): %d ta sayt", len(skipped))
        do_search = do_tg = True
        if BF_PART:
            kind, _, sh = BF_PART.partition(":")
            i, n = (int(x) for x in sh.split("/")) if sh else (0, 1)
            do_search = kind == "search"
            do_tg = kind == "tg"
            self.tg_shard = (i, n) if do_tg else None
            sites = [x for j, x in enumerate(sites) if kind == "sites" and j % n == i]
            log.info("Qism: %s — saytlar %d, telegram %s, qidiruv %s", BF_PART, len(sites), do_tg, do_search)
            _t = threading.Timer(BF_DEADLINE, lambda: (log.warning("Vaqt chegarasi — to'xtatildi"), os._exit(0)))
            _t.daemon = True     # ish erta tugasa, jarayon taymerni kutib o'tirmasin
            _t.start()
        self.fetch_pool = cf.ThreadPoolExecutor(64)
        site_pool = cf.ThreadPoolExecutor(32)
        aux_pool = cf.ThreadPoolExecutor(2)
        _none = cf.Future(); _none.set_result([])
        self.google_hits = []
        fut_google = aux_pool.submit(self.google_layer) if do_search else _none
        fut_bing = aux_pool.submit(self.bing_layer) if do_search else _none
        fut_tg = site_pool.submit(self.telegram_layer) if do_tg else _none
        site_futs = {site_pool.submit(self.site_scan, s): s["domain"] for s in sites}
        articles = []
        for f in cf.as_completed(site_futs):
            try:
                articles += f.result()
            except Exception as e:  # noqa
                self.errors[site_futs[f]] = "scan: " + repr(e)[:150]
        log.info("Saytlar ko'rildi (%.0fs). Yangi maqolalar: %d", elapsed(), len(articles))
        try:
            articles += fut_bing.result()
        except Exception as e:  # noqa
            self.errors["bing"] = repr(e)[:150]
        log.info("Bing tugadi (%.0fs). Jami tekshiriladigan maqolalar: %d", elapsed(), len(articles))

        art_futs = [self.fetch_pool.submit(self.check_article, c) for c in articles]
        stopped = False
        for f in cf.as_completed(art_futs):
            if f.cancelled():
                continue
            try:
                c, art, err = f.result()
            except Exception as e:  # noqa
                self.errors["article"] = repr(e)[:150]
                continue
            s = self.st(c["source"])
            if err:
                s["err"] += 1
                if c.get("layer") == "Bing News":
                    base = c["title"] + "\n" + c.get("desc", "")
                    mm = self.kw.match(base, title=c["title"])
                    if mm:
                        self.add_found(url=c["url"], title=c["title"], source=c["source"], keyword=mm[1],
                                       kind=mm[0], snip=snippet(base, mm[2], mm[3]), date=c.get("date"),
                                       layer="Bing News")
                    self.mark_checked(c["url"])
                continue
            s["checked"] += 1
            self.handle_article(c, art)
            if elapsed() > RUN_BUDGET and not stopped:
                stopped = True
                log.warning("Vaqt chegarasi — qolgan maqolalar keyingi safar tekshiriladi")
                for f2 in art_futs:
                    f2.cancel()
        try:
            fut_google.result(timeout=max(5, RUN_BUDGET + 60 - elapsed()))
        except Exception as e:  # noqa
            self.errors["google"] = repr(e)[:150]
        try:
            for t in fut_tg.result(timeout=(7200 if BF_SINCE else 60)):
                self.add_found(**t)
        except Exception as e:  # noqa
            self.errors["telegram"] = repr(e)[:150]
        if not BF_SINCE:
            try:
                self.ai_process()
            except Exception as e:  # noqa
                self.errors["gemini"] = repr(e)[:150]
        # Google topgan maqola biz to'liq kuzatayotgan saytdan bo'lsa — o'tkazib yuboramiz
        # (sayt qatlami uni to'liq matn bilan topadi). Sayt ochilmagan bo'lsa — Google'dan olamiz.
        ok_domains = {d for d in self.site_domains if self.stats.get(d, {}).get("links")}
        decoded = 0
        for g in getattr(self, "google_hits", []):
            host = g.pop("host", "")
            if host and any(host == d or host.endswith("." + d) or d.endswith("." + host) for d in ok_domains):
                continue
            gk = h(web.norm_url(g["url"]))
            tk = title_key(g["title"])
            if gk in self.found_keys or (tk and tk in self.found_keys):
                continue
            real = None
            if decoded < MAX_GNEWS_DECODE and elapsed() < RUN_BUDGET + 120:
                decoded += 1
                try:
                    real = gnews.decode(g["url"], session=web.session())
                except Exception as e:  # noqa
                    self.errors["gnews"] = repr(e)[:150]
                time.sleep(1.0)
            self.st("google news")["checked"] += 1
            if not real:
                self.add_found(**g)
                continue
            if web.host_of(real) in EXCLUDE_HOSTS:
                self.found_keys.add(gk)
                continue
            # Asl maqolani ochib, to'liq matnda tekshiramiz; ochilmasa — Google ma'lumoti bilan
            c = {"url": real, "title": g["title"], "source": g["source"], "layer": "Google News",
                 "date": g.get("date"), "desc": ""}
            _, art, err = self.check_article(c)
            before = len(self.new_found)
            if art and not err:
                title = art["title"] or g["title"]
                full = "\n".join(x for x in (title, art.get("desc") or "", art["text"]) if x)
                m = self.kw.match(full, title=title, trusted=True,
                                  local=web.host_of(art.get("final") or real).endswith(".uz"))
                self.mark_checked(real)
                if m:
                    self.add_found(url=art.get("final") or real, title=title, source=g["source"], keyword=m[1],
                                   kind=m[0], snip=snippet(full, m[2], m[3]), date=art["date"] or g.get("date"),
                                   layer="Google News", img=ver.image_key(art.get("image") or ""),
                                   links=[art.get("final") or real], xk=[gk] + ([tk] if tk else []),
                                   nums=ver.numbers(title + " " + art["text"][:1500]))
            if art and not err:
                if len(self.new_found) == before:
                    self.found_keys.add(gk)       # to'liq matnda tasdiqlanmadi — o'tkazamiz
            else:
                self.add_found(**dict(g, url=real, xk=[gk]))   # sayt ochilmadi (masalan, chetdan yopiq)
        if decoded:
            log.info("Google havolalari ochildi: %d ta urinish", decoded)
        self.fetch_pool.shutdown(wait=False, cancel_futures=True)
        site_pool.shutdown(wait=False, cancel_futures=True)
        aux_pool.shutdown(wait=False, cancel_futures=True)
        for x in sites:
            d = x["domain"]
            if self.stats.get(d, {}).get("links"):
                fails.pop(d, None)
            elif self.stats.get(d, {}).get("err"):
                fails[d] = fails.get(d, 0) + 1
        seen = set(self.meta.get("sites_seen", [])) | {d for d in self.site_domains if self.stats.get(d, {}).get("links")}
        self.meta["sites_seen"] = sorted(seen)
        log.info("Tekshiruv tugadi (%.0fs). Yangi topilmalar: %d", elapsed(), len(self.new_found))
        if BF_SINCE:
            self.persist_found()     # yuborish alohida qadamda (monitor.backfill_send)
            self.cleanup_and_save()
            return
        self.send()
        try:
            self.tone_check()
        except Exception as e:      # ohang tekshiruvi xatosi asosiy ishni buzmasin
            log.warning("Ohang tekshiruvi xatosi: %s", e)
        self.persist_found()
        self.daily_summary()
        self.weekly_summary()
        try:
            self.handle_commands()
        except Exception as e:      # buyruqlar xatosi asosiy tekshiruvni buzmasin
            log.warning("Buyruqlar xatosi: %s", e)
        self.cleanup_and_save()
        self.write_summary()

    def persist_found(self):
        if not self.new_found or BF_SINCE:
            return
        DATA.mkdir(exist_ok=True)
        with self.found_path.open("a", encoding="utf-8") as f:
            for r in self.new_found:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------ Telegram
    def send(self):
        """Toza topilmalar — arxiv kanaliga (jadval o'zi ilib oladi), muammolilari — egasiga."""
        token = os.environ.get("TG_BOT_TOKEN")
        dm = Telegram(token, os.environ.get("TG_CHAT_ID"))
        ch = Telegram(token, ARCHIVE_CHAT) if ARCHIVE_CHAT else None
        silent = NOW.hour >= 23 or NOW.hour < 7
        # shu tekshiruvda topilgan boshqa til versiyalari (o'zbekchasiga ustunlik berish uchun)
        group = {}
        for r in self.new_found:
            if r.get("alt_of"):
                group.setdefault(r["alt_of"], []).append(r)
        self.pending.sort(key=lambda r: r.get("date") or r.get("found_at") or "")
        sent = to_dm = 0
        rest = []
        for r in self.pending:
            if sent + to_dm >= MAX_SEND:
                rest.append(r)
                continue
            cand = r
            opts = [r] + [a for a in group.get(r["k"], []) if "news.google." not in a["url"]]
            if len(opts) > 1:
                cand = min(opts, key=lambda x: (LANG_PRIORITY.get(x.get("lang"), 9),
                                                0 if self._tg_preferred(x) else 1, opts.index(x)))
                if cand is not r:
                    log.info("O'zbekcha versiya tanlandi: %s o'rniga %s", r["url"], cand["url"])
                    r["sent_as"] = cand["url"]
            why = problem_reason(cand)
            ok = False
            if not why and ch is not None:
                url = channel_url(cand, self)
                if url is None:      # shu maqola oldin yuborilgan (kanal posti sayt havolasiga olib boradi)
                    continue
                if url != cand["url"]:
                    cand.setdefault("xk", []).append(h(web.norm_url(url)))
                    self.found_keys.add(h(web.norm_url(url)))
                    cand["sent_as"] = url
                ok = bool(ch.send(channel_text(cand, url), silent=True, preview_url=url))
                if ok:
                    self.tone_queue(cand, "kanalga yuborilgan")
                if ok and cand.get("notify_dm"):
                    dm.send("🤖 <i>Gemini: " + html.escape(cand.get("ai_reason", "")) + "</i>\n" + format_message(cand),
                            silent=silent, preview_url=url)
                if ok:
                    sent += 1
                    time.sleep(1.5)
                    continue
                why = "Kanalga yuborib bo'lmadi (bot admin emasmi?)"
            text = (f"⚠️ <i>{html.escape(why)}</i>\n" if why else "") + format_message(cand)
            if dm.send(text, silent=silent, preview_url=cand["url"] if cand.get("layer") == "Telegram" else None):
                to_dm += 1
                self.tone_queue(cand, "sizga yuborilgan")
            else:
                r["tries"] = r.get("tries", 0) + 1
                if r["tries"] < 5:
                    rest.append(r)
        self.pending = rest
        self.sent = sent
        self.sent_dm = to_dm
        self.msgs = {}
        self.alt_queue = []
        log.info("Telegram: kanalga %d, egasiga %d, navbatda qoldi %d", sent, to_dm, len(rest))

    def tone_queue(self, r, where):
        if r.get("kind") == "gemini":
            return
        q = self.meta.setdefault("tone_pending", [])
        q.append({"k": r.get("k"), "url": r.get("url"), "title": (r.get("title") or "")[:200],
                  "source": r.get("source"), "where": where,
                  "snip": re.sub(r"<[^>]+>", "", html.unescape(r.get("snippet") or ""))[:500]})
        del q[:-120]

    def tone_check(self, force=False):
        """Yuborilganlar ohangini Gemini bilan baholaydi (alohida kalit GEMINI_OHANG_KEY).
        Bepul tarif kuniga 20 so'rov — shuning uchun navbat to'planib, ~75 daqiqada bir marta bitta so'rov.
        Negativlar egasiga alohida xabar bo'lib boradi va data/negativ.jsonl'ga yoziladi."""
        q = self.meta.get("tone_pending") or []
        if not q or not ai.tone_available():
            return
        last = self.meta.get("tone_last")
        if not force and last and NOW - dt.datetime.fromisoformat(last) < dt.timedelta(minutes=TONE_GAP_MIN):
            return
        part = q[:60]
        res = ai.tone_batch([(x["title"], x["snip"]) for x in part])
        self.meta["tone_last"] = NOW.isoformat(timespec="seconds")
        if res is None:
            log.info("Ohang tekshiruvi: Gemini javob bermadi, navbatda %d", len(q))
            return
        self.meta["tone_pending"] = q[len(part):]
        log.info("Ohang tekshiruvi: %d ta, negativ %d", len(part), len(res))
        if not res:
            return
        dm = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID"))
        DATA.mkdir(exist_ok=True)
        with (DATA / "negativ.jsonl").open("a", encoding="utf-8") as f:
            for i, why in sorted(res.items()):
                x = part[i]
                f.write(json.dumps(dict(x, neg=why, at=NOW.isoformat(timespec="seconds")), ensure_ascii=False) + "\n")
                dm.send(f"🔴 <b>Negativ</b> ({x['where']}): <i>{html.escape(why or 'tanqidiy material')}</i>\n"
                        f"<a href=\"{html.escape(x['url'])}\">{html.escape(x['title'] or x['url'])}</a>\n"
                        f"{html.escape(x.get('source') or '')}", silent=False, preview_url=x["url"])

    def _tg_preferred(self, r):
        return r.get("layer") == "Telegram" and ver.outlet(r) in getattr(self, "tg_prefer", set())

    def daily_summary(self):
        today = NOW.strftime("%Y-%m-%d")
        if NOW.hour < 21 or self.meta.get("summary_day") == today:
            return
        tg = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID"))
        if tg.send("\n".join(self.daily_lines()), silent=True, preview=False):
            self.meta["summary_day"] = today

    def daily_lines(self, now=None, partial=False):
        now = now or NOW
        today = now.strftime("%Y-%m-%d")
        day_recs = []
        if self.found_path.exists():
            for line in self.found_path.read_text("utf-8").splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                # boshqa til versiyalari (alt_of) alohida chiqish emas — sanalmaydi
                if (r.get("found_at") or "").startswith(today) and not r.get("alt_of"):
                    day_recs.append(r)
        day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
        have = {(r.get("url") or "").lower().rstrip("/") for r in day_recs}
        day_recs += [q for q in self.extra_sent(day0, now) if q["url"].lower().rstrip("/") not in have]
        by_src = {}
        for r in day_recs:
            by_src[r["source"]] = by_src.get(r["source"], 0) + 1
        top = sorted(by_src.items(), key=lambda x: -x[1])[:15]
        head = f"soat {now.strftime('%H:%M')} holatiga" if partial else "Kunlik yakun"
        lines = [f"📊 <b>{head} — {now.strftime('%d.%m.%Y')}</b>",
                 f"Bugun topilgan chiqishlar: <b>{len(day_recs)}</b>", ""]
        lines += [f"• {html.escape(s)} — {n}" for s, n in top]
        lines += [""] + self.run_health_lines()
        return lines

    def weekly_summary(self, now=None):
        """Har juma 18:00 dan keyingi birinchi tekshiruvda: oxirgi 7 kun — umumiy va OAVlar kesimida top 20."""
        now = now or NOW
        today = now.strftime("%Y-%m-%d")
        force = os.environ.get("FORCE_WEEKLY") == "1"      # qo'lda (workflow_dispatch) qayta yuborish
        if not force and (now.weekday() != 4 or now.hour < 18 or self.meta.get("weekly_day") == today):
            return
        tg = Telegram(os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_CHAT_ID"))
        if tg.send("\n".join(self.weekly_lines(now)), silent=False, preview=False):
            self.meta["weekly_day"] = today
            log.info("Haftalik hisobot yuborildi")
        else:
            log.warning("Haftalik hisobot yuborilmadi — keyingi tekshiruvda qayta urinadi")

    def _report_src(self):
        return getattr(self, "src", None) or yaml.safe_load((ROOT / "config/sources.yml").read_text("utf-8"))

    def merge_site_tg(self, recs):
        """Hisobot uchun: sayt va uning o'z Telegram kanalidagi bir xil material — bitta chiqish.
        Kanal -> sayt: sources.yml (telegram_kanal_nashr, haftalik_asosiy.kanallar)."""
        src = self._report_src()
        cmap = {str(k).lstrip("@").lower(): ver.site_key("https://" + str(v)) for k, v in
                (src.get("telegram_kanal_nashr") or {}).items()}
        for o in src.get("haftalik_asosiy") or []:
            if o.get("hostlar"):
                for c in o.get("kanallar") or []:
                    cmap.setdefault(c.lower(), ver.site_key("https://" + o["hostlar"][0]))
        out, tg = [], []
        for r in recs:
            u = r.get("url") or ""
            if web.host_of(u) == "t.me":
                c = u.split("t.me/")[1].split("/")[0].lower()
                if c in cmap:
                    r = dict(r, outlet=cmap[c])
                    tg.append(r)
                    continue
            out.append(r)
        sites = {}
        for r in out:
            sites.setdefault(ver.outlet(r), []).append(r)
        for r in tg:
            same = False
            for x in sites.get(r["outlet"], []):
                try:
                    same = ver.same_story(r, x)
                except (KeyError, TypeError, ValueError):
                    same = False
                if same:
                    break
            if not same:
                out.append(r)
        return out

    def main_outlets(self, recs):
        """sources.yml: haftalik_asosiy — har hafta ko'rsatiladigan OAVlar (0 ta bo'lsa ham)."""
        res = []
        for o in self._report_src().get("haftalik_asosiy") or []:
            keys = {ver.site_key("https://" + x) for x in o.get("hostlar") or []}
            chans = {"t.me/" + x.lower() for x in o.get("kanallar") or []}
            n = sum(1 for r in recs if ver.outlet(r) in keys or ver.outlet(r).lower() in chans)
            res.append((o["nom"], n))
        return res

    def extra_sent(self, start, end):
        """Monitoringdan tashqari kanalga yuborilganlar (data/qolda.jsonl): qo'lda va orqaga sanab."""
        out, f = [], DATA / "qolda.jsonl"
        if not f.exists():
            return out
        for line in f.read_text("utf-8").splitlines():
            try:
                q = json.loads(line)
                t = dt.datetime.fromisoformat(q.get("sent_at") or "")
            except (json.JSONDecodeError, ValueError):
                continue
            t = t.astimezone(TZ) if t.tzinfo else t.replace(tzinfo=TZ)
            if start <= t <= end:
                host = web.host_of(q["url"])
                src = "t.me/" + q["url"].split("t.me/")[1].split("/")[0] if host == "t.me" else host
                out.append({"url": q["url"], "title": q.get("title", ""), "source": src,
                            "layer": q.get("via") or "qo'lda", "found_at": q.get("sent_at")})
        # Qayta ko'rib chiqish (orqaga) bilan kanalga yuborilganlar: chiqqan sanasi bo'yicha sanaladi
        bs = DATA / "backfill_sent.txt"
        sent_k = set(bs.read_text("utf-8").split()) if bs.exists() else set()
        seen = set()
        for fp in sorted(DATA.glob("bf*/*.jsonl")):
            for line in fp.read_text("utf-8").splitlines():
                try:
                    r = json.loads(line)
                    t = dt.datetime.fromisoformat(r.get("date") or "")
                except (json.JSONDecodeError, ValueError):
                    continue
                if r.get("k") not in sent_k or r["k"] in seen:
                    continue
                t = t.astimezone(TZ) if t.tzinfo else t.replace(tzinfo=TZ)
                if start <= t <= end:
                    seen.add(r["k"])
                    out.append(dict(r, layer=(r.get("layer") or "?") + " (orqaga)"))
        return out

    def weekly_lines(self, now=None):
        now = now or NOW
        start = now - dt.timedelta(days=7)
        later_sent = set()      # keyin qo'lda / tekshiruv bilan kanalga yuborilganlar
        for name in ("backfill_sent.txt", "manual_sent.txt"):
            f = DATA / name
            if f.exists():
                later_sent |= {x.strip() for x in f.read_text("utf-8").splitlines() if x.strip()}
        recs, first, seen = [], None, set()
        if self.found_path.exists():
            for line in self.found_path.read_text("utf-8").splitlines():
                try:
                    r = json.loads(line)
                    t = dt.datetime.fromisoformat(r.get("found_at") or "")
                except (json.JSONDecodeError, ValueError):
                    continue
                t = t.astimezone(TZ) if t.tzinfo else t.replace(tzinfo=TZ)
                first = t if first is None or t < first else first
                if start <= t <= now and r.get("k") not in seen:
                    seen.add(r.get("k"))
                    recs.append(r)
        to_channel = [r for r in recs if (not r.get("alt_of") and not problem_reason(r)) or r.get("k") in later_sent]
        # Monitoringdan tashqari kanalga yuborilganlar (qo'lda, orqaga sanab) — data/qolda.jsonl
        have = {(r.get("url") or "").lower().rstrip("/") for r in to_channel}
        for q in self.extra_sent(start, now):
            if q["url"].lower().rstrip("/") not in have:
                to_channel.append(q)
        to_dm = [r for r in recs if not r.get("alt_of") and problem_reason(r) and r.get("k") not in later_sent]
        alts = [r for r in recs if r.get("alt_of") and r.get("k") not in later_sent]
        to_channel = self.merge_site_tg(to_channel)
        layers, by_oav = {}, {}
        for r in to_channel:
            layers[r.get("layer") or "?"] = layers.get(r.get("layer") or "?", 0) + 1
            o = ver.outlet(r)
            by_oav[o] = by_oav.get(o, 0) + 1
        is_ai = lambda r: str(r.get("keyword", "")).startswith("AI:")
        ai = sum(1 for r in recs if not r.get("alt_of") and is_ai(r))
        ai_dm = sum(1 for r in to_dm if is_ai(r))
        top = sorted(by_oav.items(), key=lambda x: (-x[1], x[0]))[:20]
        shown = max(start, first) if first else start
        ts = sorted(t for t in set(self.meta.get("run_log", [])) if t >= start.timestamp())
        gap = max((b - a for a, b in zip(ts, ts[1:])), default=0)
        lines = [f"📈 <b>Haftalik hisobot — {shown.strftime('%d.%m')}–{now.strftime('%d.%m.%Y')}</b>",
                 f"Kanalga ketgan chiqishlar: <b>{len(to_channel)}</b>"]
        if layers:
            lines.append("• " + ", ".join(f"{html.escape(k)}: {v}" for k, v in sorted(layers.items(), key=lambda x: -x[1])))
        lines += [f"OAVlar soni: {len(by_oav)}",
                  f"Tekshirishga (sizga) yuborilgan: {len(to_dm)}",
                  f"Gemini topgan: {ai} (shundan sizga yuborilgan: {ai_dm})",
                  f"Boshqa til/nusxa sifatida tashlangan: {len(alts)}", "",
                  "<b>OAVlar kesimida top 20:</b>"]
        lines += [f"{i}. {html.escape(o)} — {n}" for i, (o, n) in enumerate(top, 1)] or ["—"]
        main = self.main_outlets(to_channel)
        if main:
            lines += ["", "<b>Asosiy OAVlar:</b>"] + [f"• {html.escape(n)} — {c}" for n, c in main]
        if ts:
            g = f", eng uzoq tanaffus: {gap // 3600} soat {gap % 3600 // 60} daq" if gap else ""
            lines += ["", f"Tekshiruvlar ({dt.datetime.fromtimestamp(ts[0], TZ).strftime('%d.%m %H:%M')} dan): {len(ts)} ta{g}"]
        return lines

    def handle_commands(self, tg=None):
        """Egasi botga yozgan /kunlik, /haftalik buyruqlariga javob (har tekshiruvda bir marta o'qiladi)."""
        owner = (os.environ.get("TG_CHAT_ID") or "").strip()
        tg = tg or Telegram(os.environ.get("TG_BOT_TOKEN"), owner)
        if not tg.token or not owner:
            return
        if not self.meta.get("cmds_set"):
            if tg.set_commands([("kunlik", "Bugungi hisobot (hozirgacha)"), ("haftalik", "Oxirgi 7 kun hisoboti")]):
                self.meta["cmds_set"] = 1
        want, last_id, pages = [], None, 0
        while pages < 10:
            ok, ups, err = tg.updates(None if last_id is None else last_id + 1)
            pages += 1
            if not ok:
                log.warning("Buyruqlarni o'qib bo'lmadi: %s", err)
                if "409" in err and not self.meta.get("cmd_warned"):
                    if tg.send("⚠️ /kunlik va /haftalik ishlamayapti: monitoring botiga webhook ulangan "
                               f"({html.escape(err)}). Webhookka tegmadim.", preview=False):
                        self.meta["cmd_warned"] = 1
                return
            if not ups:
                break
            for u in ups:
                last_id = max(last_id or 0, u.get("update_id", 0))
                m = u.get("message") or {}
                if str((m.get("chat") or {}).get("id")) != owner:
                    continue
                cmd = (m.get("text") or "").strip().split()[0].split("@")[0].lower() if m.get("text") else ""
                if cmd in ("/kunlik", "/haftalik") and cmd not in want:
                    want.append(cmd)
        for cmd in want:
            lines = self.daily_lines(partial=True) if cmd == "/kunlik" else self.weekly_lines()
            tg.send("\n".join(lines), preview=False)
        if want:
            log.info("Buyruqlar bajarildi: %s", ", ".join(want))

    def run_health_lines(self):
        """Bugungi tekshiruvlar soni va eng uzoq tanaffus (zanjir uzilganini ko'rish uchun)."""
        day0 = NOW.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        ts = sorted(set(self.meta.get("run_log", [])) | {int(NOW.timestamp())})
        prev = [t for t in ts if t < day0]
        today = [t for t in ts if t >= day0]
        seq = prev[-1:] + today
        gap, ga, gb = 0, None, None
        for a, b in zip(seq, seq[1:]):
            if b - a > gap:
                gap, ga, gb = b - a, a, b
        hm = lambda t: dt.datetime.fromtimestamp(t, TZ).strftime("%H:%M")  # noqa: E731
        out = [f"Bugungi tekshiruvlar: <b>{len(today)}</b> ta"]
        ty = self.meta.get("tg_yangi") or {}
        if ty.get("day") == NOW.strftime("%Y-%m-%d") and (ty.get("oqildi") or ty.get("miss")):
            nm = len(ty.get("miss") or [])
            out.append(f"Yangi formatdagi Telegram postlari: o'qildi {ty.get('oqildi', 0)}, "
                       f"o'qilmadi {nm}{' ⚠️' if nm else ''}")
        if gap > 90 * 60:
            out.append(f"⚠️ Eng uzoq tanaffus: <b>{gap // 3600} soat {gap % 3600 // 60} daq</b> ({hm(ga)}–{hm(gb)})")
        else:
            out.append("Tanaffus 1,5 soatdan oshmadi ✅")
        return out

    # ------------------------------------------------------------ saqlash
    def cleanup_and_save(self):
        lim = NOW.timestamp() - CHECKED_KEEP_DAYS * 86400
        self.checked = {k: v for k, v in self.checked.items() if v >= lim}
        STATE.mkdir(exist_ok=True)
        self.meta["alt_carry"] = getattr(self, "alt_queue_carry", [])
        self.meta["baseline_done"] = sorted(self.baseline_done | self.baseline_new)
        self.meta["tg_seen"] = sorted(self.tg_seen | self.tg_seen_new)
        self.meta["last_run_ts"] = int(NOW.timestamp())
        self.meta["run_log"] = (self.meta.get("run_log", []) + [int(NOW.timestamp())])[-400:]   # ~1 hafta
        for name, obj in (("checked.json", self.checked), ("feeds.json", self.feeds),
                          ("pending.json", self.pending), ("meta.json", self.meta), ("msgs.json", self.msgs)):
            (STATE / name).write_text(json.dumps(obj, ensure_ascii=False, default=str), "utf-8")
        run = {"time": NOW.isoformat(timespec="seconds"), "seconds": round(elapsed()),
               "bootstrap": self.bootstrap, "new_found": len(self.new_found), "sent": getattr(self, "sent", 0),
               "pending": len(self.pending), "checked_total": len(self.checked),
               "sources": self.stats, "errors": dict(list(self.errors.items())[:80])}
        (STATE / "last_run.json").write_text(json.dumps(run, ensure_ascii=False, indent=1, default=str), "utf-8")
        print("RUN_STATS " + json.dumps(run, ensure_ascii=False, default=str))

    def write_summary(self):
        p = os.environ.get("GITHUB_STEP_SUMMARY")
        rows = ["| Manba | Havolalar | RSS | Tekshirildi | Topildi | Xato |", "|---|---|---|---|---|---|"]
        for s, v in sorted(self.stats.items(), key=lambda x: (-x[1]["found"], x[0])):
            rows.append(f"| {s} | {v['links']} | {v['feeds']} | {v['checked']} | {v['found']} | {v['err']} |")
        txt = (f"## OAV monitoring — {NOW.strftime('%d.%m.%Y %H:%M')}\n\n"
               f"Yangi topilmalar: **{len(self.new_found)}**, yuborildi: **{getattr(self, 'sent', 0)}**, "
               f"navbatda: {len(self.pending)}, vaqt: {elapsed():.0f}s\n\n" + "\n".join(rows) + "\n")
        if p:
            with open(p, "a", encoding="utf-8") as f:
                f.write(txt)
        else:
            print(txt)


def BeautifulText(s: str) -> str:
    if not s:
        return ""
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(s)).split())


def lang_tag(r):
    lg = r.get("lang")
    return f" ({lg})" if lg and lg != "?" and r.get("layer") != "Google News" else ""


def alt_line(extra):
    if not extra:
        return ""
    seen, parts = set(), []
    for lg, url in extra:
        if url in seen:
            continue
        seen.add(url)
        parts.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(lg)}</a>')
    return "\n🌐 Boshqa versiyalari: " + " · ".join(parts)


URL_RE = re.compile(r"https?://\S+")


TG_HEAD_JUNK = re.compile(r"#\w+|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|[|•·—–]")


def tg_title(text):
    """Telegram post sarlavhasi: "#Axborot24 | 28.11.2026", "📌", "#STATISTIKA" kabi qatorlar o'tkaziladi,
    kamida 2 so'z va 8 harfli birinchi qator olinadi (topilmasa — birinchi qator)."""
    lines = [x.strip() for x in (text or "").split("\n") if x.strip()]
    for line in lines[:6]:
        core = TG_HEAD_JUNK.sub(" ", line)
        if len(re.findall(r"[^\W\d_]", core)) >= 8 and len(core.split()) >= 2:
            return line[:150]
    return (lines[0] if lines else "")[:150]


TONE_GAP_MIN = 75     # 24*60/75 ≈ 19 so'rov kuniga (bepul tarif: 20)


def problem_reason(r):
    if "news.google." in (r.get("url") or ""):
        return "Google havolasi: asl manzil aniqlanmadi — tekshiring"
    if r.get("kind") == "taxminiy":
        return "Taxminiy moslik — tekshiring"
    if r.get("kind") == "gemini":
        return "Gemini topdi (kanalga yuborilmadi): " + (r.get("ai_reason") or "")[:300]
    if r.get("kind") == "shubhali":
        return r.get("why") or "Ikkilanadigan holat: yonida boshqa davlat nomi bor — qo'mitamizmi, tekshiring"
    return None


def channel_url(r, run):
    """Rasmiy Telegram kanali o'z saytidagi maqolaga havola bersa — sayt havolasi yuboriladi."""
    if r.get("layer") != "Telegram":
        return r["url"]
    outlet = r.get("outlet") or ""
    if not outlet or outlet.startswith("t.me"):
        return r["url"]
    if outlet in getattr(run, "tg_prefer", set()):      # bu nashrda kanal posti afzal (sources.yml: telegram_ustun)
        return r["url"]
    for u in r.get("links") or []:
        if ver.site_key(u) == outlet and web.looks_like_article(u):
            if h(web.norm_url(u)) in run.found_keys:
                return None
            return u
    return r["url"]


def _when(r):
    for key in ("date", "found_at"):
        if r.get(key):
            try:
                return dt.datetime.fromisoformat(r[key]).astimezone(TZ)
            except ValueError:
                pass
    return NOW


def channel_text(r, url):
    """Arxiv kanali uchun: havola, sarlavha, sana, iqtibos. Postda bitta havola bo'lishi shart."""
    d = _when(r)
    u = html.escape(url)
    if r.get("layer") == "Telegram":
        return f"{u}\n{d.strftime('%d.%m %H:%M')}"
    title = html.escape(URL_RE.sub("", r.get("title") or "").strip())
    lines = [u]
    if title:
        lines.append(f"📰 <b>{title}</b>")   # jadval birinchi qalin matnni sarlavha deb oladi
    lines.append(f"🗓 {d.strftime('%d.%m.%Y')}")
    # topilgan so'z qalin va tagi chizilgan; jadval sarlavhani postdagi birinchi qalin yozuvdan oladi —
    # sarlavha undan oldin turgani uchun iqtibosdagi qalin so'z sarlavha bo'lib ketmaydi
    snip = URL_RE.sub("", r.get("snippet") or "").replace("<b>", "<b><u>").replace("</b>", "</u></b>").strip()
    if snip:
        lines.append(f"<blockquote>{snip[:700]}</blockquote>")
    return "\n".join(lines)


LAYER_ICON = {"Google News": "🔎", "Bing News": "🔎", "sayt": "🗞", "Telegram": "✈️"}


def format_message(r):
    """Birinchi qatorda — ochiq havola, pastda sarlavha, manba, vaqt va matndan parcha."""
    title = html.escape(r.get("title") or "(sarlavhasiz)")
    date = ""
    if r.get("date"):
        try:
            d = dt.datetime.fromisoformat(r["date"]).astimezone(TZ)
            date = " · " + d.strftime("%d.%m %H:%M")
        except ValueError:
            pass
    lines = [html.escape(r["url"])]
    if r.get("layer") == "Telegram":
        lines.append(f"✈️ <b>{html.escape(r.get('source') or '')}</b>{date}")
        return "\n".join(lines)
    lines.append(f"{LAYER_ICON.get(r.get('layer'), '🗞')} <b>{title}</b>")
    lines.append(f"🌐 {html.escape(r.get('source') or '')}{lang_tag(r)}{date}")
    if r.get("kind") == "taxminiy":
        lines.append("🔎 <i>taxminiy</i>")
    elif r.get("snippet"):
        lines.append("")
        lines.append(r["snippet"][:700])
    return "\n".join(lines)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        stream=sys.stdout)
    logging.getLogger("urllib3").setLevel(logging.ERROR)
    Run().run()


if __name__ == "__main__":
    main()
