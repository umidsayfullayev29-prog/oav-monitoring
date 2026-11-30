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
