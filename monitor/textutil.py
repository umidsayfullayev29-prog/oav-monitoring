"""Matnni normallashtirish va kalit so'zlarni topish."""
import re
import html as htmllib

# Ro'yxatga olish iboralari ("aholini ro'yxatga olish", "aholi ro'yxati") — har qanday davlatning ro'yxatga olishi
# bo'lishi mumkin: sarlavha boshqa davlat haqida bo'lsa, gapning o'zida O'zbekiston bo'lishi shart (30.11, Hindiston)
CENSUS = re.compile(r"royxat|рўйхат")
CENSUS_ANY = re.compile(r"royxat|рўйхат|перепис|census|sayım|siyahı")
# Ro'yxatga olish MA'LUMOT MANBAI sifatida: "natijalariga ko'ra", "ma'lumotlariga ko'ra", "по данным переписи",
# "согласно итогам переписи", "перепись показала", "according to the census"
class Kind(str):
    """Topilma turi ("aniq"/"shubhali"/...) + nega shubhali ekanligi (egasiga boradigan izoh)."""
    def __new__(cls, v, why=None):
        o = str.__new__(cls, v)
        o.why = why
        return o


WHY_FOREIGN = "Yonida boshqa davlat nomi bor — qo'mitamizmi, tekshiring"
WHY_TITLE_FOREIGN = "Sarlavha boshqa davlat haqida, matnda O'zbekiston bor — qo'mitamizmi, tekshiring"
WHY_CENSUS = "Qo'mita nomi yo'q, ro'yxatga olish faqat o'tib ketgan eslatma — kanalga kerakmi, tekshiring"
WHY_NOT_OURS = "Mavzu davlat qarzi (qo'mitaniki emas), ro'yxatga olish tilga olingan — kanalga kerakmi, tekshiring"
WHY_AGENCY = "Qo'mita boshqa idoralar ro'yxati ichida (byudjet va h.k.) — kanalga kerakmi, tekshiring"
WHY_DECREE = "Qo'mita faqat qaror/hujjat loyihasidagi vazifa sifatida tilga olingan — kanalga kerakmi, tekshiring"
# Gapda qo'mitaga vazifa yuklanmoqda ("... e'lon qilib borishi", "будут отслеживать")
DUTY = re.compile(
    r"qilib\s+bor(ish|adi|adilar)|e.?lon\s+qilishi\b|\bborishi\b|yuklatil|zimmasiga|mas.?ul\s+etib|vazifa\s+(etib\s+)?belgilan"
    r"|қилиб\s+бор(иш|ади)|эълон\s+қилиши\b|\bбориши\b|юклатил|зиммасига|масъул\s+этиб"
    r"|(будут|будет|смогут|сможет)\s+(\w+\s+)?(отслеживать|публиковать|вести|использовать|мониторить|раскрывать)"
    r"|поручен|возлага|обязан|должн\w+\s+(\w+\s+)?(публиковать|вести|обеспечи)"
    r"|(will|shall)\s+(\w+\s+)?(monitor|publish|track|be\s+responsible)")
# Matnda normativ hujjat (loyiha) haqida gap ketmoqda
DECREE = re.compile(r"qaror|қарор|farmon|фармон|loyiha|лойиҳа|nizom|низом|постановлен|указ\b|указа|проект|положени"
                    r"|regulation\.gov|resolution|decree|draft")
WHY_OPEN = "Ochiq ma'lumotlar (vaqtincha kuzatuv) — faqat sizga"

# Vaqtincha kuzatuv: O'zbekiston ochiq ma'lumotlar reytingi (faqat egasiga, kanalga emas)
# 2026-12-29: egasi so'rovi bilan to'xtatildi (qayta yoqish: True)
OPEN_DATA_ON = False
OPEN_DATA = re.compile(
    r"open\s*data|opendata|data\.egov\.uz|\bodin\b|открытост\w*\s+данн|ochiq\s+ma.?lumotlar\s+(portal|reyting|indeks)"
    r"|(ochiq\s+ma.?lumot|очиқ\s+маълумот|открыт\w*\s+данн)\w*.{0,60}(reyting|рейтинг|indeks|индекс|portal|портал)"
    r"|(reyting|рейтинг|indeks|индекс)\w*.{0,60}(ochiq\s+ma.?lumot|очиқ\s+маълумот|открыт\w*\s+данн)")

NOT_OURS = re.compile(r"davlat\s+qarz|давлат\s+қарз|госдолг|государственн\w+\s+долг|public\s+debt|government\s+debt|sovereign\s+debt|debt\s+ratio|tashqi\s+qarz|ташқи\s+қарз|внешн\w+\s+долг")
CENSUS_SOURCE = re.compile(
    r"(natija|yakun|malumot|ma.lumot)\w*\s*(ga\s+kora|ga\s+ko.ra|bo.?yicha|asosida)"
    r"|(натижа|якун|маълумот)\w*\s*(га\s+кўра|бўйича|асосида)"
    r"|(ga\s+ko.?ra|га\s+кўра)"
    r"|(по|согласно)\s+(предварительн\w+\s+)?(данн|итог|результат|материал)\w*\s+(\w+\s+){0,3}перепис"
    r"|согласно\s+перепис|на\s+основ\w+\s+(\w+\s+){0,2}(итог|результат|данн)\w*\s+(\w+\s+){0,3}перепис"
    r"|based\s+on\s+(the\s+)?(results\s+of\s+)?(the\s+)?(\w+\s+){0,3}census"
    r"|перепис\w*(\s+\w+){0,4}\s+(показал|выявил|насчитал|зафиксировал|установил)"
    r"|(итог|результат)\w*\s+перепис\w*(\s+\w+){0,4}\s+(показал|свидетельств|составил)"
    r"|according\s+to\s+(the\s+)?(\w+\s+){0,4}census|census\s+(data|results?|figures)\s+(show|reveal|indicat)"
    r"|census\s+(found|showed|revealed|counted)"
    # natijalar e'lon qilindi / итоги переписи опубликованы — qo'mita faoliyati
    r"|(natija|yakun)\w*\s+(e.?lon|ma.?lum)\s+qilin|(натижа|якун)\w*\s+(эълон|маълум)\s+қилин"
    r"|(итог|результат)\w*\s+(\w+\s+){0,4}перепис\w*(\s+\w+){0,3}\s+(объявлен|опубликован|подвед|представлен)"
    r"|подвел\w*\s+итог\w*\s+перепис"
    r"|(natija|yakun)\w*dan\s+olin|(натижа|якун)\w*дан\s+олин|aniqlan|аниқлан|ma.lum\s+bo.ldi|маълум\s+бўлди|iqtisodiy\s+birlik|иқтисодий\s+бирлик|hisobga\s+olindi|ҳисобга\s+олинди"
    r"|пересчит|пересмотр|выявлен|census\s+revision|revised|выявил")

DIGEST = re.compile(r"dayjest|дайжест|digest")

# O'zbekcha iboralar: idora egasi (davlat) doim oldinda yoziladi — "Tojikiston statistika agentligi".
UZ_PHRASE = re.compile(r"qomita|қўмита|agentlig|агентлиг|bolim|бўлим|royxat|рўйхат")
# Iboradan keyin davlat nomi faqat shunday yopishgan bo'lsa egasi hisoblanadi:
# "комитета по статистике Кыргызстана", "Statistics Agency of (the Republic of) Tajikistan",
# "Агентства по статистике при Президенте Республики Таджикистан"
ATTACHED = re.compile(r"^\w*\s+(?:under\s+the\s+president\s+|при\s+президенте\s+)?(?:of\s+)?(?:the\s+)?"
                      r"(?:republic\s+of\s+|республики\s+)?$")

APOS = set("'ʻʼ‘’`´ʹ′")
COMBINING_DOT = "̇"
# Yangi lotin yozuvi (Özbekiston, qömita, yaşaydi, ğ, ç) va turkiy harflar — odatiy o'zbek lotiniga
NEW_LATIN = {"ö": "o", "ő": "o", "ō": "o", "ŏ": "o", "ğ": "g", "ǵ": "g", "ş": "sh", "ș": "sh",
             "ç": "ch", "ı": "i", "ñ": "ng"}


def norm_with_map(s: str):
    """Kichik harf, tutuq belgilarisiz, bo'sh joylar siqilgan matn va
    har bir belgining asl matndagi o'rni (snippet uchun)."""
    out, idx = [], []
    prev_space = True
    for i, ch in enumerate(s):
        if ch in APOS or ch == COMBINING_DOT:
            continue
        if ch.isspace():
            if prev_space:
                continue
            out.append(" ")
            idx.append(i)
            prev_space = True
            continue
        if ch == "İ":
            low = "i"
        else:
            low = ch.lower().replace(COMBINING_DOT, "")
        if low == "ё":
            low = "е"
        low = "".join(NEW_LATIN.get(c, c) for c in low)
        for c in low:
            out.append(c)
            idx.append(i)
        prev_space = False
    return "".join(out), idx


def norm(s: str) -> str:
    return norm_with_map(s or "")[0]


def norm_pattern(p: str) -> str:
    p = "".join(ch for ch in p if ch not in APOS)
    p = p.replace("İ", "i").lower().replace(COMBINING_DOT, "").replace("ё", "е")
    return "".join(NEW_LATIN.get(c, c) for c in p)


class Matcher:
    """Kalit so'zlarni topadi.

    strong  — har doim hisoblanadi, faqat yonida (±60 belgi) BOSHQA davlat nomi
              bo'lsa va O'zbekiston nomi bo'lmasa — tashlab yuboriladi
              (masalan, "Tojikiston statistika agentligi").
    context — umumiy ibora: yonida (±120 belgi) yoki sarlavhada O'zbekiston nomi
              bo'lishi kerak; O'zbekiston saytlarida (trusted=True) matnning
              istalgan joyida O'zbekiston nomi bo'lsa yetarli.
    """

    def __init__(self, cfg: dict):
        comp = lambda lst: [re.compile(norm_pattern(p)) for p in (lst or [])]
        self.strong = comp(cfg.get("strong"))
        self.context = comp(cfg.get("context"))
        self.markers = [norm(m) for m in cfg.get("uzbekistan_markers", [])]
        fm = [re.escape(norm(m)) for m in cfg.get("foreign_markers", [])]
        self.foreign = re.compile(r"\b(?:" + "|".join(fm) + ")") if fm else None
        self.stat_words = [norm(w) for w in cfg.get("stat_words", [])]
        weak = cfg.get("weak") or {}
        self.weak = comp(weak.get("patterns")) if weak.get("enabled") else []

    def has_marker(self, t: str) -> bool:
        return any(m in t for m in self.markers)

    def _dist(self, t, s, e, w, finder, after=None):
        a = max(0, s - w)
        win = t[a: e + (w if after is None else after)]
        best = None
        for ms, me in finder(win):
            ms += a
            me += a
            d = 0 if (ms < e and me > s) else (s - me if me <= s else ms - e)
            best = d if best is None else min(best, d)
        return best

    @staticmethod
    def _sentence(t, s, e, w):
        """Ibora turgan gapning chegaralari (har tomonga ko'pi bilan w belgi)."""
        a = max(0, s - w)
        cut = max(t.rfind(". ", a, s), t.rfind("! ", a, s), t.rfind("? ", a, s), t.rfind("\n", a, s))
        if cut >= 0:
            a = cut + 1
        b = min(len(t), e + w)
        stop = [x for x in (t.find(". ", e, b), t.find("! ", e, b), t.find("? ", e, b), t.find("\n", e, b)) if x >= 0]
        if stop:
            b = min(stop)
        return a, b

    def _foreign_near_sentence(self, t, s, e):
        """Faqat shu gap ichida, iboraga yopishgan holda (oldida 30, ortida 22 belgi)."""
        a = max(0, s - 30)
        cut = max(t.rfind(". ", a, s), t.rfind("! ", a, s), t.rfind("? ", a, s), t.rfind("\n", a, s))
        if cut >= 0:
            a = cut + 1
        b2 = e + 22
        stop = [x for x in (t.find(". ", e, b2), t.find("\n", e, b2)) if x >= 0]
        if stop:
            b2 = min(stop)
        # oldidagi davlat nomi (O'zbekiston nomi ikki tomonda ham hisobga olinadi) yoki keyin yopishgan davlat nomi
        return self._foreign_near(t[a:b2], s - a, e - a, s - a, 0, b2 - e) or self._attached_after(t, s, e)

    def _attached_after(self, t, s, e, w=60):
        """Iboradan keyin unga bevosita yopishgan davlat nomi bormi ("... по статистике Кыргызстана").
        "По данным Нацкомстата, экспорт в Казахстан" — yopishmagan, hisobga olinmaydi."""
        if not self.foreign or UZ_PHRASE.search(t[s:e]):
            return False
        win = t[e:e + w]
        m = self.foreign.search(win)
        return bool(m and ATTACHED.match(win[:m.start()]))

    def _marker_count(self, t):
        return len(re.findall("|".join(re.escape(m) for m in self.markers), t)) if self.markers else 0

    def _foreign_near(self, t, s, e, before=45, after=22, m_after=None):
        """Ibora yonida (oldida 45, ortida 22 belgi) boshqa davlat nomi
        O'zbekiston nomidan yaqinroq turibdimi: "Tojikiston statistika agentligi",
        "комитет по статистике Кыргызстана", "Statistics Agency of Kazakhstan"."""
        if not self.foreign:
            return False
        df = self._dist(t, s, e, before, lambda x: [(m.start(), m.end()) for m in self.foreign.finditer(x)], after)
        if df is None:
            return False
        dm = self._dist(t, s, e, before, lambda x: [(m.start(), m.end()) for mk in self.markers
                                                    for m in re.finditer(re.escape(mk), x)],
                        after if m_after is None else m_after)
        return dm is None or df < dm

    AGENCY = re.compile(r"(vazirlig|qo.mitas|agentlig|inspeksiyas|xizmati\b|министерств|комитет|агентств|"
                        r"инспекци|вазирлиг|қўмитас|агентлиг|ministry|committee|agency)", re.I)

    def _only_duty(self, t: str, rx) -> bool:
        """Qo'mita har safar faqat vazifa yuklanayotgan gapda tilga olingan va matn hujjat (loyiha) haqida."""
        if not DECREE.search(t):
            return False
        ms = list(rx.finditer(t))
        if not ms:
            return False
        for m in ms:
            a, b = self._sentence(t, m.start(), m.end(), 250)
            if not DUTY.search(t[a:b]):
                return False
        return True

    def _census_main(self, t: str, nt: str, m) -> bool:
        """Ro'yxatga olish material mavzusimi yoki ma'lumot manbaimi: sarlavhada bor, matnda 2+ marta,
        yoki "... natijalariga ko'ra" / "по данным переписи" shaklida. Aks holda — o'tib ketgan eslatma."""
        # mavzu qo'mitaniki emas (davlat qarzi — Iqtisodiyot va moliya vazirligi): ro'yxatga olish
        # manba sifatida keltirilsa ham — egasiga
        if NOT_OURS.search(nt or t[:300]):
            self._census_why = WHY_NOT_OURS
            return False
        self._census_why = WHY_CENSUS
        if nt and CENSUS_ANY.search(nt):
            return True
        # qo'mita boshqa (ro'yxatga olishdan tashqari) ibora bilan ham tilga olingan
        if any(p.search(t) for p in self.strong + self.context if not CENSUS_ANY.search(p.pattern)):
            return True
        if len(m.re.findall(t)) >= 2:
            return True
        return self._census_as_source(t, m.start(), m.end())

    def _census_as_source(self, t: str, s: int, e: int) -> bool:
        """Ro'yxatga olish shu gapda ma'lumot manbai sifatida keltirilganmi ("... natijalariga ko'ra", "по данным переписи")."""
        a, b = self._sentence(t, s, e, 160)
        return bool(CENSUS_SOURCE.search(t[a:b]))

    def _agency_list(self, t: str, s: int, e: int) -> bool:
        """Topilgan joy atrofida (±250 belgi) yana 3+ ta boshqa idora nomi bo'lsa — bu idoralar ro'yxati."""
        a, b = max(0, s - 250), min(len(t), e + 250)
        return len(self.AGENCY.findall(t[a:s] + " " + t[e:b])) >= 3

    def match(self, text: str, title: str = "", trusted: bool = False, local: bool = False):
        """(turi, topilgan ibora, boshlanish, tugash) — asl matn bo'yicha, yoki None.

        turi: "aniq" — kanalga; "shubhali" — ikkilanadigan holat, egasiga shaxsan yuboriladi:
          * ibora boshqa davlat nomi sababli tashlanadi, lekin matnda O'zbekiston ham bor
            (faqat local=True — O'zbek saytlari va Telegram kanallari uchun);
          * sarlavha boshqa davlat haqida, matnda O'zbekiston 3+ marta tilga olingan."""
        t, idx = norm_with_map(text or "")
        if not t:
            return None
        found = None
        doubt = None
        uz_any = self.has_marker(t)
        nt = norm(title) if title else ""
        # dayjest sarlavhasi bir nechta xabardan iborat ("Hamas ..., Tramp ... – kun dayjesti") — bitta davlat haqida emas
        title_foreign = bool(nt and self.foreign and self.foreign.search(nt) and not self.has_marker(nt)
                             and not DIGEST.search(nt))
        for p in self.strong:
            census = bool(CENSUS.search(p.pattern))
            for m in p.finditer(t):
                if census and title_foreign:
                    a, b = self._sentence(t, m.start(), m.end(), 120)
                    if self.has_marker(t[a:b]) and not self._foreign_near(t, m.start(), m.end(), 120, 120):
                        found = ("aniq", m)
                        break
                    if self._marker_count(t) >= 3:
                        found = ("shubhali", m, WHY_TITLE_FOREIGN)    # matnda O'zbekiston 3+ marta — egasi hal qiladi
                        break
                    if doubt is None and uz_any:
                        doubt = m
                    continue
                if (title_foreign and not self.has_marker(t[:m.start()])
                        and self._foreign_near(t, m.start(), m.end(), 250, 0)) \
                        or self._foreign_near_sentence(t, m.start(), m.end()):
                    # boshqa davlat idorasi ko'rinadi; matnda O'zbekiston ham bo'lsa — ikkilanadigan holat
                    if doubt is None and uz_any:
                        doubt = m
                    continue
                found = ("aniq", m)
                break
            if found:
                break
        if not found:
            title_has = self.has_marker(norm(title)) if title else False
            any_marker = trusted and uz_any
            for p in self.context:
                for m in p.finditer(t):
                    s, e = m.start(), m.end()
                    if self._foreign_near(t, s, e, 45, 0, 22) or self._attached_after(t, s, e):
                        if doubt is None and uz_any:
                            doubt = m
                        continue  # "... Kazakhstan statistics agency" kabi
                    kind = "aniq"
                    if title_foreign:
                        # Sarlavha boshqa davlat haqida: O'zbekiston nomi shu gapning o'zida bo'lishi shart
                        # (sahifadagi "Read more: Uzbek airline..." kabi begona havolalar hisobga olinmaydi)
                        a, b = self._sentence(t, s, e, 120)
                        if self.has_marker(t[a:b]) and not self._foreign_near(t, s, e, 120, 120):
                            found = ("aniq", m)
                            break
                        if self._marker_count(t) < 3:
                            if doubt is None and uz_any:
                                doubt = m
                            continue
                        kind = Kind("shubhali", WHY_TITLE_FOREIGN)   # O'zbekiston 3+ marta tilga olingan, lekin sarlavha boshqa davlat haqida
                    near = self.has_marker(t[max(0, s - 120): e + 120])
                    if near and not self._foreign_near(t, s, e, 120, 120):
                        found = (kind, m)
                        break
                    if (title_has or any_marker) and not self._foreign_near(t, s, e, 350, 200):
                        found = (kind, m)
                        break
                    if (near or title_has or any_marker) and doubt is None:
                        doubt = m        # O'zbekiston bor, lekin boshqa davlat nomi undan yaqinroq
                if found:
                    break
        if not found and doubt is not None and local:
            found = ("shubhali", doubt, WHY_FOREIGN)
        if found and found[0] == "aniq" and title_foreign:
            # Sarlavha boshqa davlat haqida: topilgan gapning o'zida O'zbekiston bo'lmasa — kanalga emas, egasiga
            a, b = self._sentence(t, found[1].start(), found[1].end(), 120)
            if not self.has_marker(t[a:b]):
                found = ("shubhali", found[1], WHY_TITLE_FOREIGN)
        if found and CENSUS_ANY.search(found[1].re.pattern) and self.foreign \
                and not self.has_marker(t) and not (nt and self.has_marker(nt)) \
                and self.foreign.search(t) \
                and not any(p.search(t) for p in self.strong + self.context if not CENSUS_ANY.search(p.pattern)):
            # Boshqa davlatning aholini ro'yxatga olishi (AQSh, Rossiya...): O'zbekiston va qo'mita tilga olinmagan
            return None
        if found and found[0] == "aniq" and CENSUS_ANY.search(found[1].re.pattern) \
                and not self._census_main(t, nt, found[1]):
            # Qo'mita nomi yo'q, faqat ro'yxatga olish tilga olingan va u ma'lumot manbai sifatida emas
            # ("с учётом результатов переписи") — egasi hal qiladi
            found = ("shubhali", found[1], self._census_why)
        if found and found[0] == "aniq" and not (nt and found[1].re.search(nt)) and self._only_duty(t, found[1].re):
            # Qo'mita faqat qaror loyihasidagi vazifa sifatida ("... narxlarni e'lon qilib borishi") — egasiga
            found = ("shubhali", found[1], WHY_DECREE)
        if found and found[0] == "aniq" and self._agency_list(t, found[1].start(), found[1].end()):
            # Qo'mita boshqa idoralar ro'yxati ichida (byudjet taqsimoti va h.k.) — egasi hal qiladi
            found = ("shubhali", found[1], WHY_AGENCY)
        if OPEN_DATA_ON and not found:
            mo = OPEN_DATA.search(t)
            if mo and self.has_marker(t):
                found = ("shubhali", mo, WHY_OPEN)
        if not found:
            for p in self.weak:
                m = p.search(t)
                if m:
                    found = ("umumiy", m)
                    break
        if not found:
            return None
        kind, m = found[0], found[1]
        why = found[2] if len(found) > 2 else getattr(found[0], "why", None)
        if kind == "shubhali" and not why:
            why = WHY_FOREIGN
        kind = Kind(kind, why if kind == "shubhali" else None)
        start = idx[m.start()]
        end = idx[m.end() - 1] + 1
        while end < len(text) and (text[end].isalnum() or text[end] in APOS):
            end += 1
        return kind, text[start:end], start, end


def snippet(text: str, start: int, end: int, width: int = 170) -> str:
    """Topilgan joy atrofidagi parcha, HTML uchun xavfsiz, topilgan so'z qalin."""
    a = max(0, start - width)
    b = min(len(text), end + width)
    if a > 0:
        sp = text.find(" ", a)
        if 0 <= sp < start:
            a = sp + 1
    if b < len(text):
        sp = text.rfind(" ", end, b)
        if sp > end:
            b = sp
    pre = htmllib.escape(text[a:start])
    mid = htmllib.escape(text[start:end])
    post = htmllib.escape(text[end:b])
    s = f"{'…' if a > 0 else ''}{pre}<b>{mid}</b>{post}{'…' if b < len(text) else ''}"
    return re.sub(r"\s+", " ", s).strip()
