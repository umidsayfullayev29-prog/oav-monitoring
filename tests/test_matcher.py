"""Kalit so'z qoidalarini tekshirish: python -m pytest tests (yoki python tests/test_matcher.py)."""
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor.textutil import Matcher  # noqa: E402

M = Matcher(yaml.safe_load((Path(__file__).resolve().parent.parent / "config/keywords.yml").read_text("utf-8")))

CASES = [
    # (matn, sarlavha, topilishi kerakmi)
    ("Oʻzbekiston Respublikasi Milliy statistika qoʻmitasi maʼlumotlariga koʻra, inflyatsiya pasaydi.", "", True),
    ("Миллий статистика қўмитасининг маълумотига кўра", "", True),
    # yangi lotin yozuvi (ö, ş, ğ, ç)
    ("Bu haqda Milliy statistika qömitasi aholini röyxatga oliş natijalari asosida maʼlum qildi.",
     "Özbekistonda eng yoş aholi Surxondaryo viloyatida yaşaydi", True),
    ("По данным Нацкомстата", "", True),
    ("По данным комитета по статистике, в Ташкенте", "", True),
    ("According to the National Statistics Committee of Uzbekistan, exports rose", "", True),
    ("Milliy statistika qo'mitasi ma'lumotlariga ko'ra, Rossiyaga eksport oshdi", "Rossiyaga eksport oshdi", True),
    ("O'zbekistondan Rossiyaga eksport. Rossiya bilan savdo. Milliy statistika qo'mitasi ma'lumotlariga ko'ra, eksport oshdi",
     "Rossiyaga eksport oshdi", True),
    ("Тожикистон статистика агентлиги маълумотларига кўра", "", False),
    ("Qirgʻiziston Milliy statistika qoʻmitasi maʼlumotlariga koʻra", "", False),
    ("Over 36,000 Kazakh tourists visited Tajikistan. The Statistics Agency of Kazakhstan reported. Uzbekistan", "", False),
    ("Жители Кыргызстана. По данным Национального статистического комитета, население выросло. Узбекистан", "", False),
    ("Yana bir masala. Qirg‘iziston aholisi oshmoqda. Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, aholi 1,7 foizga ko‘paygan.",
     "Qirg‘iziston tog‘li qishloqlardagi onalarga katta pul", False),
    ("Türkiye İstatistik Kurumu verilerine göre", "", False),
    ("Lorem ipsum statistika", "", False),
    ("2026-yilda aholini roʻyxatga olish boshlanadi", "", True),
    ("Biznesni ro'yxatga olish jarayonida tadbirkorlar", "", True),
    ("Аҳоли ва қишлоқ хўжалигини рўйхатга олиш ўтказилади", "", True),
    ("Перепись населения в Узбекистане пройдет в 2026 году", "", True),
    ("Перепись населения в России показала", "Итоги переписи в России", False),
    ("Uzbekistan will hold its first population census in 2026", "", True),
    ("Qozog'istonda aholini ro'yxatga olish natijalari e'lon qilindi", "Qozog'iston aholisi", False),
    ("Opta статистика агентлиги маълумотларига кўра, Ҳусанов", "Гвардиола Ҳусанов ҳақида", False),
    ("Opta statistika agentligi maʼlumotlariga koʻra", "", False),
]


def test_cases():
    bad = []
    for text, title, expect in CASES:
        got = M.match(text, title=title, trusted=True) is not None
        if got != expect:
            bad.append((text[:70], expect, got))
    assert not bad, bad


if __name__ == "__main__":
    test_cases()
    print("OK", len(CASES))


def test_foreign_agency_france_uk_rejected():
    """28.11: Insee (Fransiya), ONS (Buyuk Britaniya) — qo'mita emas."""
    import yaml
    from pathlib import Path
    from monitor.textutil import Matcher
    m = Matcher(yaml.safe_load((Path(__file__).resolve().parent.parent / "config/keywords.yml").read_text("utf-8")))
    fr = ("Fransiya iqtisodiyoti uçinçi çorakda retsessiyaga kirdi. Mamlakat YAIM 0,2 foizga qisqardi. "
          "Bu haqda “Insee” milliy statistika agentligiga tayanib, “The Wall Street Journal” xabar berdi.")
    assert m.match(fr, title="Fransiya iqtisodiyoti texnik tanazzulga yuz tutdi – WSJ", trusted=True) is None
    uk = ("Buyuk Britaniya hukumati doimiy yashash huquqini olish shartlarini kuchaytirmoqchi. Bu haqda mamlakat "
          "Milliy statistika boshqarmasi (ONS) ma’lum qildi.")
    assert m.match(uk, title="Buyuk Britaniya doimiy yashash huquqini olish shartlarini qat’iylashtirmoqchi",
                   trusted=True) is None
    # o'zimizniki qoladi
    uz = "Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, 2026 yilda YAIM 7,7 foizga o‘sdi."
    assert m.match(uz, title="YAIM 7,7 foizga o‘sdi", trusted=True) is not None


def test_foreign_title_census_needs_uzbekistan_in_sentence():
    """30.11: kabar.kg — Qirg'iziston haqidagi maqola, pastdagi "Uzbek airline" havolasi hisobga olinmaydi."""
    title = "Number of livestock in exceeds 9M in Kyrgyzstan"
    txt = ("As of 2026 there are 2,118,463 head of cattle. The agricultural census was conducted this year between "
           "March 20 and April 10. Read more Business news Uzbek airline launches charter flights from Bishkek")
    assert M.match(txt, title=title, trusted=True) is None
    # sarlavha boshqa davlat haqida, lekin gapning o'zida O'zbekiston bor — qoladi
    txt2 = "Uzbekistan's agricultural census was completed in April, officials said."
    assert M.match(txt2, title="Kyrgyzstan and Uzbekistan farmers compared", trusted=True) is not None


OWN_WITHOUT_UZBEKISTAN = [
    # (sarlavha, matn) — O'zbekiston so'zisiz, lekin bizniki: topilishi shart
    ("Inflyatsiya pasaydi", "Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, yanvar–sentabrda inflyatsiya 6,6 foiz."),
    ("Qozog‘istonga eksport 20 foizga oshdi", "Milliy statistika qo‘mitasi ma’lumotiga ko‘ra, Qozog‘istonga eksport oshdi."),
    ("Xitoy bilan savdo 13 mlrd dollardan oshdi", "Statistika qo‘mitasi Xitoy bilan savdo aylanmasi 13,2 mlrd dollar ekanini aytdi."),
    ("Экспорт в Казахстан вырос", "По данным Национального комитета по статистике, экспорт в Казахстан вырос на 12%."),
    ("Экспорт в Казахстан вырос", "По данным Нацкомстата, экспорт в Казахстан вырос на 12%."),
    ("Kazakh Coal Costs Greenhouse Operators $110 a Tonne",
     "Uzbekistan's greenhouse operators pay more. Uzbek importers say. In Uzbekistan the price rose. "
     "According to the State Committee on Statistics, retail prices rose."),
]
FOREIGN_AGENCIES = [
    ("Рост населения", "По данным Национального комитета по статистике Кыргызстана, население выросло."),
    ("Tourists", "According to the Statistics Agency of Tajikistan, the country welcomed 1.7 million tourists."),
    ("Рост", "Агентство по статистике при Президенте Республики Таджикистан сообщило о росте."),
    ("Population", "The National Statistical Committee of the Kyrgyz Republic reported growth."),
]


def test_own_mentions_without_uzbekistan_word():
    for title, txt in OWN_WITHOUT_UZBEKISTAN:
        assert M.match(txt, title=title, trusted=True) is not None, txt


def test_foreign_agencies_after_phrase():
    for title, txt in FOREIGN_AGENCIES:
        assert M.match(txt, title=title, trusted=True) is None, txt


def test_doubtful_cases_go_to_owner():
    """30.11: ikkilanadigan holatlar — "shubhali" (shaxsan egasiga), faqat O'zbek manbalarida."""
    txt = ("Qirg‘iziston Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, aholi 7,3 mln kishiga yetdi. "
           "O‘zbekistonda esa bu ko‘rsatkich 38 mln.")
    r = M.match(txt, title="Qo‘shnida aholi o‘sdi", trusted=True, local=True)
    assert r and r[0] == "shubhali"
    assert M.match(txt, title="Qo‘shnida aholi o‘sdi", trusted=True, local=False) is None
    # O'zbekiston umuman tilga olinmagan bo'lsa — shubha yo'q, shunchaki xorijiy
    txt2 = "Qirg‘iziston Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, aholi 7,3 mln kishiga yetdi."
    assert M.match(txt2, title="Qo‘shnida aholi o‘sdi", trusted=True, local=True) is None
    # sarlavha boshqa davlat haqida, O'zbekiston 3+ marta — shubhali
    _, txt3 = OWN_WITHOUT_UZBEKISTAN[-1]
    assert M.match(txt3, title="Coal from Kazakhstan costs greenhouses $110 a tonne", trusted=True)[0] == "shubhali"
    # oddiy o'z chiqishimiz — aniq
    assert M.match("Milliy statistika qo‘mitasi ma’lumotlariga ko‘ra, inflyatsiya pasaydi.",
                   title="Inflyatsiya", trusted=True, local=True)[0] == "aniq"


def test_foreign_country_in_other_languages():
    """30.11: icma.az — "Ermənistan Statistika Komitəsi" (ozarbayjon tilida), sahifa chetida "Özbəkistan" bor."""
    title = "Ermənistanda əhalinin 17.3 faizi yoxsuldur Hökumət vədlərini yerinə yetirə bilməyib | Icma.az"
    txt = ("Yoxsulluq səviyyəsi 2025-ci ilin yekunlarına əsasən 17,3 faiz təşkil edib. Ermənistan Statistika "
           "Komitəsinin dərc etdiyi rəsmi rəqəmlərə görə, ifrat yoxsulluq 0,5 faizə düşüb. "
           "Digər xəbərlər: Özbəkistan prezidenti Bakıya səfər edəcək.")
    assert M.match(txt, title=title, trusted=True) is None
    own = "Özbəkistan Statistika Komitəsinin məlumatına görə, ölkədə inflyasiya 6,5 faiz olub."
    assert M.match(own, title="Özbəkistanda inflyasiya 6,5 faiz", trusted=True)[0] == "aniq"


def test_foreign_title_census_and_safety_net():
    """30.11: gapim.uz — Hindiston: "aholini ro'yxatga olish" boshqa davlatniki; boshqa davlat sarlavhali topilmalar
    gapda O'zbekiston bo'lmasa — kanalga emas, egasiga."""
    t = "Hindiston parlamentdagi o‘rinlar sonini oshirish va saylov xaritasini qayta chizish bo‘yicha qonun loyihasi"
    x = ("Hindiston hukumati qonun loyihasini taqdim etdi. U chegaralarni 2011-yilgi aholini ro‘yxatga olish "
         "ma’lumotlari asosida qayta chizishga ruxsat beradi.")
    assert M.match(x, title=t, trusted=True, local=True) is None
    # dayjest — bitta davlat haqida emas
    d = M.match("Aholini ro‘yxatga olishning yakuniy natijalari e’lon qilindi.",
                title="Hamas Isroilga javob qaytarmoqchi, Tramp Putinni kutyapti – kun dayjesti", trusted=True)
    assert d and d[0] == "aniq"
    # boshqa davlat sarlavhasi + bizning qo'mita: gapda O'zbekiston yo'q — egasiga; bor — kanalga
    t2 = "Qozog‘istonga eksport 20 foizga oshdi"
    a = M.match("Milliy statistika qo‘mitasi ma’lumotiga ko‘ra, Qozog‘istonga eksport oshdi.", title=t2, trusted=True)
    b = M.match("Milliy statistika qo‘mitasi ma’lumotiga ko‘ra, O‘zbekistondan Qozog‘istonga eksport oshdi.",
                title=t2, trusted=True)
    assert a[0] == "shubhali" and b[0] == "aniq"


def test_agency_list_goes_to_owner():
    import yaml
    from monitor.textutil import Matcher
    k = Matcher(yaml.safe_load(open("config/keywords.yml", encoding="utf-8")))
    t = ("Iqtisodiyot vazirligi — 1,02 trln Raqobat qoʻmitasi — 70,21 mlrd Davaktiv agentligi — 141,35 mlrd "
         "Bandlik vazirligi — 668,97 mlrd Milliy statistika qoʻmitasi — 579,53 mlrd Tashqi ishlar vazirligi — 1,54 trln")
    assert k.match(t, title="2027 yilda davlat idoralari byudjetdan qancha mablagʻ oladi?", local=True)[0] == "shubhali"
    t2 = "Milliy statistika qoʻmitasi maʼlumotiga koʻra, Oʻzbekistonda transport xizmatlari 15,5 foiz oshdi."
    assert k.match(t2, title="Transport xizmatlari", local=True)[0] == "aniq"


def test_census_passing_mention_goes_to_owner():
    # ro'yxatga olish faqat o'tib ketgan eslatma — egasiga
    t = ("Ўзбекистонда давлат қарзи бўйича янги тартиб таклиф қилинди. Ҳисоб палатаси хулосасида "
         "аҳолини рўйхатга олиш ўтказилгани ҳам қайд этилган. Қарз ЯИМга нисбатан 30 фоиз атрофида.")
    m = M.match(t, title="Давлат қарзини жалб қилиш тартиби ўзгаради", local=True)
    assert m and m[0] == "shubhali"
    # manba sifatida — kanalga
    t2 = ("O'zbekistonda 16 yoshga to'lmagan bolalar 12,5 million. Raqamlar aholini ro'yxatga olish "
          "natijalaridan olingan.")
    assert M.match(t2, title="Bolalar soni", local=True)[0] == "aniq"
    t3 = "Aholini ro'yxatga olish ma'lumotlariga ko'ra, O'zbekiston aholisi 38 million kishi."
    assert M.match(t3, title="Aholi soni", local=True)[0] == "aniq"
    # sarlavhada ro'yxatga olish — mavzu, kanalga
    assert M.match(t, title="Aholini ro'yxatga olish: qarz hisobi", local=True)[0] == "aniq"


def test_census_in_debt_news_goes_to_owner():
    t = ("O‘zbekistonning davlat qarzi to‘qqiz oyda 2 milliard dollardan ko‘proqqa oshdi. "
         "Qarzning YAIMdagi ulushi, jumladan, aholini ro‘yxatga olish yakunlari bo‘yicha iqtisodiyotning "
         "qayta baholanishi tufayli 23,6 foizgacha kamaydi.")
    m = M.match(t, title="O‘zbekistonning davlat qarzi to‘qqiz oyda 2 milliard dollardan ko‘proqqa oshdi", local=True)
    assert m and m[0] == "shubhali"


def test_doubt_reason_text():
    from monitor.textutil import WHY_CENSUS, WHY_NOT_OURS, WHY_OPEN
    t = ("Ўзбекистонда давлат қарзи бўйича янги тартиб таклиф қилинди. Ҳисоб палатаси хулосасида "
         "аҳолини рўйхатга олиш ўтказилгани ҳам қайд этилган.")
    m = M.match(t, title="Давлат қарзини жалб қилиш тартиби ўзгаради", local=True)
    assert m[0] == "shubhali" and m[0].why == WHY_NOT_OURS
    t2 = ("Ўзбекистонда ипотека бозори кенгаяди. Ҳисоботда аҳолини рўйхатга олиш ўтказилгани ҳам қайд этилган. "
          "Банклар кредит ҳажмини оширади.")
    m2 = M.match(t2, title="Ипотека бозори кенгаяди", local=True)
    assert m2[0] == "shubhali" and m2[0].why == WHY_CENSUS
    t3 = "O'zbekiston Open Data Inventory reytingida 2026 yilda pasaydi. Ochiq ma'lumotlar portali yangilanmagan."
    # Ochiq ma'lumotlar kuzatuvi 2026-12-29 da to'xtatilgan — endi olinmaydi
    assert M.match(t3, title="Ochiq ma'lumotlar reytingi", local=True) is None
    # O'zbekiston yo'q — olinmaydi
    assert M.match("Kazakhstan open data portal updated.", title="Open data", local=True) is None


def test_tone_batch_parsing(monkeypatch):
    from monitor import ai
    monkeypatch.setenv("GEMINI_OHANG_KEY", "x")
    monkeypatch.setattr(ai, "generate", lambda body, s=None, t=60, key=None: {"negativ": [{"i": 1, "sabab": "raqamlarga shubha"}, {"i": 9}]})
    assert ai.tone_batch([("a", "b"), ("c", "d")]) == {1: "raqamlarga shubha"}
    monkeypatch.setattr(ai, "generate", lambda body, s=None, t=60, key=None: None)
    assert ai.tone_batch([("a", "b")]) is None


def test_open_data_generic_phrase_ignored():
    t = "Ўзбекистонда энергетика ислоҳоти ҳақида очиқ маълумот кўзга ташланмади. Метан заправкалар ёпилди."
    assert M.match(t, title="Энергетика", local=True) is None
    t2 = "Ўзбекистон очиқ маълумотлар рейтингида 30 поғона пастлади."
    # kuzatuv to'xtatilgan — endi olinmaydi
    assert M.match(t2, title="Рейтинг", local=True) is None


def test_decree_duty_mention_goes_to_owner():
    from monitor.textutil import WHY_DECREE
    t = ("Adliya vazirligi qaror loyihasini muhokamaga qo'ydi. Tadbirkorlarga hokimlik ruxsatisiz bozor ochish "
         "imkoni beriladi. Milliy statistika qo'mitasi hamda Raqobatni rivojlantirish qo'mitasi bozorlardagi narxlar "
         "o'zgarishini hududlar kesimida muntazam e'lon qilib borishi belgilanmoqda.")
    m = M.match(t, title="Tadbirkorlarga hokimlik ruxsatisiz bozor ochish imkoni", local=True)
    assert m and m[0] == "shubhali" and m[0].why == WHY_DECREE
    r = ("Проект постановления опубликован. Комитет по конкуренции и Национальный комитет по статистике "
         "будут отслеживать изменение цен на рынках в разрезе регионов.")
    assert M.match(r, title="Бизнесу упростят открытие рынков", local=True)[0] == "shubhali"
    # qo'mitaning o'z xabari — kanalga
    t2 = "Milliy statistika qo'mitasi ma'lumotlariga ko'ra, yanvar-noyabrda inflyatsiya 7,1 foizni tashkil etdi."
    assert M.match(t2, title="Inflyatsiya", local=True)[0] == "aniq"


def test_foreign_census_ignored():
    t = ("Demokratlar 2028-yilgi qurultoyni Filadelfiyada o‘tkazadi. Aholini ro‘yxatga olish ma’lumotlariga ko‘ra, "
         "Pensilvaniya aholisining qariyb 10,9 foizi qora tanlilar. AQSh saylovlarida bu shtat muhim.")
    assert M.match(t, title="Demokratlar 2028-yilgi qurultoyni Filadelfiyada o‘tkazadi", local=True) is None
    # O'zbekiston bor — o'zimizniki
    t2 = "Aholini ro‘yxatga olish ma’lumotlariga ko‘ra, O‘zbekiston aholisi 38 million kishi. AQSh bilan solishtirganda yosh."
    assert M.match(t2, title="Aholi soni", local=True)[0] == "aniq"


def test_msq_abbreviation():
    assert M.match("МСҚга кўра, январь–ноябрь ойларида қурилиш ишлари бажарилди.", title="", local=True)[0] == "aniq"
    assert M.match("MSQning ma'lumotlariga ko'ra inflyatsiya pasaydi.", title="", local=True)[0] == "aniq"
    assert M.match("The MSQ questionnaire was used in the study.", title="", local=True) is None
    assert M.match("По данным МСК 12:00 по Москве", title="", local=True) is None
