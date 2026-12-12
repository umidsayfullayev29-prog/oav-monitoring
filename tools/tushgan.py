"""Tushib qolganlarni tekshirish (faqat o'qiydi, hech narsa yubormaydi).
Oxirgi N soatdagi Telegram postlari va Google News natijalaridan qo'mitaga oid (keng qidiruv) materiallarni
topib, kanalga yuborilganlar (data/found.jsonl) bilan solishtiradi. Natija: data/tushgan.md"""
import concurrent.futures as cf, datetime as dt, html, json, re, sys, time
from pathlib import Path
import feedparser, yaml
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import web  # noqa: E402
from monitor.textutil import Matcher, snippet  # noqa: E402
from monitor.main import EXCLUDE_TG, EXCLUDE_HOSTS, tg_title  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOURS = int(sys.argv[1]) if len(sys.argv) > 1 else 48
NOW = dt.datetime.now(dt.timezone.utc)
SINCE = NOW - dt.timedelta(hours=HOURS)
kw = Matcher(yaml.safe_load((ROOT / "config/keywords.yml").read_text("utf-8")))
src = yaml.safe_load((ROOT / "config/sources.yml").read_text("utf-8"))
LOOSE = re.compile(
    r"(statisti\w*|статисти\w*)\s+(qo.?mit|қўмит|committee|комитет|agentlig|агентлиг|агентств|boshqarma|бошқарма|bo.?lim|бўлим)"
    r"|(комитет\w*|committee)\s+(по|on|for)\s+(статистик|statistic)|нацкомстат|узстат|uzstat|\bstat\.uz"
    r"|(biznes|aholi|бизнес|аҳоли)\w*\s+ro.?yxatga\s+ol|(бизнес|аҳоли)\w*\s+рўйхатга\s+ол|перепис\w*\s+(бизнес|населен)"
    r"|business\s+census|population\s+census", re.I)

OPEN = len(sys.argv) > 2 and sys.argv[2] == "open"
if OPEN:   # ochiq ma'lumotlar bo'yicha (O'zbekiston bilan) — hammasi, yuborilgani ham ko'rsatiladi
    from monitor.textutil import OPEN_DATA, norm  # noqa: E402
    _od = OPEN_DATA

    RAW_OPEN = re.compile(r"open\s*data|ochiq\s+ma\S{0,2}lumot|очиқ\s+маълумот|открыт\w*\s+данн|data\.egov|opendata", re.I)

    class _L:
        @staticmethod
        def search(t):
            if not kw.has_marker(norm(t or "")):
                return None
            return RAW_OPEN.search(t or "")
    LOOSE = _L

sent = [json.loads(l) for l in open(ROOT / "data/found.jsonl", encoding="utf-8")]
sent_urls = {r["url"].lower().rstrip("/") for r in sent}
norm_t = lambda s: re.sub(r"\W+", "", (s or "").lower())[:60]
sent_titles = {norm_t(r.get("title")) for r in sent if r.get("title")}
# Telegram: bir xil matn boshqa kanalda — alohida chiqish, shuning uchun sarlavha faqat shu kanal ichida solishtiriladi
sent_tg_titles = {(r["url"].lower().split("/")[3], norm_t(r.get("title"))) for r in sent
                  if r.get("title") and "t.me/" in r.get("url", "")}

rows, unread = [], 0
chans = [c.strip().lstrip("@").lower() for c in (src.get("telegram_channels") or []) + (src.get("telegram_channels_filtered") or [])]
chans = sorted(set(chans) - EXCLUDE_TG)

SUBS = {}


def _subs(h):
    m = re.search(r'<span class="counter_value">([\d.,]+)([KM]?)</span>\s*<span class="counter_type">(?:subscribers|obunachi|подписчик)', h)
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    return int(n * {"K": 1e3, "M": 1e6}.get(m.group(2), 1))


def chan_posts(c):
    out, url = [], f"https://t.me/s/{c}"
    for _ in range(6):
        try:
            _, h = web.fetch(url, 15)
        except Exception:  # noqa
            break
        if c not in SUBS:
            SUBS[c] = _subs(h)
        ps = web.parse_tg(h)
        if not ps:
            break
        out += ps
        dates = [p["date"] for p in ps if p["date"]]
        if not dates or min(dates) < SINCE:
            break
        first = min(int(p["post"].split("/")[1]) for p in ps)
        url = f"https://t.me/s/{c}?before={first}"
    return c, out

with cf.ThreadPoolExecutor(16) as ex:
    for c, posts in ex.map(chan_posts, chans):
        for p in posts:
            if not p["date"] or p["date"] < SINCE:
                continue
            if p["unsupported"]:
                unread += 1
                continue
            text = p["text"]
            m0 = LOOSE.search(text or "")
            if not m0:
                continue
            u = f"https://t.me/{p['post']}".lower()
            was = u in sent_urls or (p["post"].split("/")[0].lower(), norm_t(tg_title(text))) in sent_tg_titles
            if was and not OPEN:
                continue
            m = kw.match(text, title=tg_title(text), local=True)
            why = "YUBORILGAN" if OPEN and was else "mos kelmadi" if not m else ("shubhali (lichkaga)" if m[0] == "shubhali" else m[0] + " — lekin kanalda yo'q")
            n = SUBS.get(c)
            why += f" | obunachi: {n if n is not None else '?'}" + (" (<5000)" if n is not None and n < 5000 else "")
            rows.append(("Telegram", p["date"], u, tg_title(text)[:110], why, snippet(text, m0.start(), m0.end(), 110)))

QUERIES_OPEN = [("\"open data\" Uzbekistan", "en"), ("\"Open Data Inventory\" Uzbekistan", "en"),
                ("\"открытые данные\" Узбекистан", "ru"), ("\"ochiq ma'lumotlar\"", "uz"),
                ("\"очиқ маълумотлар\"", "uz"), ("ODIN Узбекистан", "ru")]
QUERIES = [("\"Milliy statistika qo'mitasi\"", "uz"), ("\"Миллий статистика қўмитаси\"", "uz"),
           ("\"комитет по статистике\" Узбекистан", "ru"), ("Нацкомстат", "ru"),
           ("\"Statistics Committee\" Uzbekistan", "en"), ("\"biznesni ro'yxatga olish\"", "uz"),
           ("\"перепись бизнеса\" Узбекистан", "ru")]
REG = {"uz": ("uz", "UZ", "UZ:uz"), "ru": ("ru", "RU", "RU:ru"), "en": ("en-US", "US", "US:en")}
import urllib.parse as up
seen = set()
for q, lang in (QUERIES_OPEN if OPEN else QUERIES):
    hl, gl, ceid = REG[lang]
    url = "https://news.google.com/rss/search?" + up.urlencode({"q": q + f" when:{max(2, HOURS // 24)}d", "hl": hl, "gl": gl, "ceid": ceid})
    try:
        _, t = web.fetch(url, 20)
    except Exception as e:  # noqa
        print("google xato:", q, e); continue
    for e in feedparser.parse(t).entries:
        title = html.unescape(e.get("title", ""))
        host = web.host_of((e.get("source") or {}).get("href") or "")
        if host in EXCLUDE_HOSTS:
            continue
        d = dt.datetime(*e.published_parsed[:6], tzinfo=dt.timezone.utc) if e.get("published_parsed") else None
        if d and d < SINCE:
            continue
        base = re.sub(r"\s+-\s+[^-]+$", "", title)
        k = norm_t(base)
        if k in seen or (k in sent_titles and not OPEN):
            continue
        seen.add(k)
        if any(norm_t(r.get("title"))[:40] == k[:40] for r in sent if r.get("source", "").endswith(host or "#")):
            continue
        rows.append(("Google/" + (host or "?"), d, e.get("link", ""), base[:110],
                     "YUBORILGAN" if k in sent_titles else "sarlavha kanalda yo'q", ""))
    time.sleep(2)

rows.sort(key=lambda r: (r[0] != "Telegram", r[1] or NOW))
out = [f"# Tushib qolganlar: oxirgi {HOURS} soat ({SINCE:%d.%m %H:%M} UTC dan)", "",
       f"Telegram kanallari: {len(chans)}, o'qib bo'lmagan yangi formatdagi postlar: {unread}", ""]
for s, d, u, t, why, sn in rows:
    out.append(f"- [{s}] {(d.strftime('%d.%m %H:%M') if d else '?')} | {why} | {t} | {u}" + (f"\n  > {sn}" if sn else ""))
Path(ROOT / "data/tushgan.md").write_text("\n".join(out), "utf-8")
print("\n".join(out))
