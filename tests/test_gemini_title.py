"""30.11: Gemini topganlari faqat egasiga; Telegram sarlavhasi heshteg/sana qatorisiz."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import main, versions as ver  # noqa: E402


def test_tg_title_skips_hashtag_date_lines():
    assert main.tg_title("#Axborot24 | 28.11.2026\n\"Vaziyatlar markazi\" raqamli platformasi ishga tushirildi\n\nmtrk.uz") \
        == "\"Vaziyatlar markazi\" raqamli platformasi ishga tushirildi"
    assert main.tg_title("📌\nO‘zbekistonga 57,6 ming chet el fuqarosi o‘qish uchun keldi") \
        == "O‘zbekistonga 57,6 ming chet el fuqarosi o‘qish uchun keldi"
    assert main.tg_title("#Статистика\nҚурилиш ишлари ҳажми 34,3 триллион сўмга етди") \
        == "Қурилиш ишлари ҳажми 34,3 триллион сўмга етди"
    assert main.tg_title("Oddiy sarlavha shu yerda\nikkinchi qator") == "Oddiy sarlavha shu yerda"
    assert main.tg_title("") == ""


def test_repeated_tv_post_is_same_story_with_real_title():
    a = dict(url="https://t.me/uzbekistan24_tvnews/301102", layer="Telegram", outlet="t.me/uzbekistan24_tvnews",
             title=main.tg_title("#Axborot24 | 28.11.2026\n\"Vaziyatlar markazi\" raqamli platformasi ishga tushirildi"),
             nums=["24", "28.11"], date="2026-11-28T17:20:24+05:00")
    b = dict(a, url="https://t.me/uzbekistan24_tvnews/301119", date="2026-11-28T23:18:33+05:00",
             title=main.tg_title("#Axborot24 | 28.11.2026\n“Vaziyatlar markazi” raqamli platformasi ishga tushirildi"))
    assert ver.same_story(a, b)
    # boshqa xabar — boshqa
    c = dict(a, url="https://t.me/uzbekistan24_tvnews/301118",
             title=main.tg_title("#Axborot24 | 28.11.2026\nMudofaa sanoatida kooperatsiya zanjiri kengaymoqda"))
    assert not ver.same_story(a, c)


def test_gemini_goes_to_owner_only():
    r = {"url": "https://t.me/uzbekistan24_tvnews/301133", "kind": "gemini", "ai_reason": "chorvachilik"}
    assert main.problem_reason(r).startswith("Gemini topdi")
    assert main.problem_reason({"url": "https://kun.uz/x", "kind": "aniq"}) is None
