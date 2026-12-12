"""Maqola matnini ajratish (web.extract_article): yon bloklar topilma bo'lib ketmasligi."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import web  # noqa: E402

BODY = "Fanlar akademiyasi harbiy sohadagi 30 ta atamaning özbekça muqobillari röyxatini tasdiqladi. " * 6


def test_post_nav_block_cut():
    # xushnudbek.uz: maqoladan keyin "Şu postdan oldin" — oldingi post sarlavhasi bilan
    html = f"""<html><head><meta property="og:title" content="30 ta harbiy atamaning özbekça muqobili"></head>
    <body><h1>30 ta harbiy atamaning özbekça muqobili kiritilmoqda</h1><article>
    <p>{BODY}</p><p>Şevron —> Uqa 👉 @xushnudbek 👈 # atama # harbiy</p>
    <p>Xushnudbek.uz @xushnudbek · 696 ming obunaçi Şu postdan oldin 27-noyabr, 2026 , 17:04
    Biznesni röyxatga oliş savolnomasi qanday töldiriladi? 17,8 ming</p></article></body></html>"""
    a = web.extract_article(html)
    assert "atamaning" in a["text"]
    assert "Biznesni" not in a["text"]


def test_post_nav_cyrillic_and_sh():
    for marker in ("Шу постдан олдин", "Shu postdan keyin"):
        body = web._cut_post_nav(BODY + " " + marker + " Миллий статистика қўмитаси")
        assert "статистика" not in body and "atamaning" in body


def test_marker_at_start_not_cut():
    # belgi matn boshida bo'lsa (200 belgidan oldin) — matn o'chirilmaydi
    t = "Shu postdan oldin " + BODY
    assert web._cut_post_nav(t) == t


def test_cut_tail_related_list():
    """01.12: spot.uz — maqola tagidagi boshqa maqolalar ro'yxati ("... — Нацкомстат") matnga qo'shilmasin."""
    from monitor import web
    body = ("В Новом Ташкенте инвесторы заключили соглашения по проектам на $5,5 млрд. " * 6 + "\n"
            "Ранее Spot писал, по какой цене предлагают квартиры.\n275\nКомментарии\nПоделиться\n\n"
            "Узбекистан не экспортировал золото три месяца подряд — Нацкомстат\n"
            "Узбекистанцам предложили работу в общепите Японии")
    out = web._cut_tail(body)
    assert "Нацкомстат" not in out and out.endswith("275")
    # boshidagi "Поделиться" tugmasi maqolani kesmaydi
    top = "Поделиться\n" + "Миллий статистика қўмитаси маълумотларига кўра ... " * 10
    assert web._cut_tail(top) == top


def test_related_link_lines_dropped():
    from monitor import web
    rel = "".join(f'<li><a href="/n{i}">В Узбекистане завершилась перепись бизнеса номер {i}</a></li>' for i in range(5))
    html = ('<html><body><h1>Заголовок</h1><div class="article-content"><ul>' + rel + '</ul>'
            + '<p>' + 'В Узбекистане ограничили доступ примерно к 80 сайтам с рекламой. ' * 5 + '</p>'
            + '<p>Как сообщили в комитете, проверки продолжатся, а <a href="/x">ссылка</a> внутри текста остаётся.</p>'
            + '<ul>' + rel + '</ul></div></body></html>')
    t = web.extract_article(html)["text"]
    assert "перепись бизнеса" not in t
    assert "ограничили доступ" in t and "ссылка" in t


def test_short_slug_only_when_enabled():
    from monitor import web
    u = "https://repost.uz/a-chego-takoy-spad"
    assert not web.looks_like_article(u)
    assert web.looks_like_article(u, short_slug=True)
    assert not web.looks_like_article("https://repost.uz/o-nas", short_slug=True)


def test_br_text_fallback():
    from monitor import web
    txt = "<br>".join(["Узбекистан почти не продавал золото за рубеж в сентябре и октябре."] * 4
                      + ["По данным Национального комитета по статистике, экспорт золота составил 5,2 млрд долларов."])
    html = f'<html><body><h1>Золото</h1><div class="nav"><a href="/">Главная</a></div><div class="full">{txt}</div></body></html>'
    t = web.extract_article(html)["text"]
    assert "Национального комитета по статистике" in t


def test_paywalled_stat_article_goes_to_dm(monkeypatch):
    from monitor import main
    import yaml
    from pathlib import Path
    r = main.Run.__new__(main.Run)
    r.kw = main.Matcher(yaml.safe_load(Path("config/keywords.yml").read_text("utf-8")))
    r.checked, r.site_domains, got = {}, {"trend.az"}, []
    monkeypatch.setattr(r, "add_found", lambda **k: got.append(k), raising=False)
    art = {"title": "Uzbekistan's trade services rise 17.7% to about $22.22 billion", "desc": "BAKU, December 3.",
           "text": "Trend Premium Get full access to Premium coverage of energy, business and regional politics.",
           "date": None, "image": "", "final": "https://www.trend.az/casia/uzbekistan/4253506.html"}
    c = {"url": art["final"], "source": "trend.az", "layer": "sayt", "baseline": False}
    r.handle_article(c, art)
    assert got and got[0]["kind"] == "shubhali"
    got.clear()
    art2 = dict(art, title="Azerbaijan and Uzbekistan discuss strategic alliance")
    r.handle_article(c, art2)
    assert not got
    # 2026-12-09 dan: "Trend\xa0Premium · Subscriber‑only" (bo'linmas probel)
    got.clear()
    art3 = dict(art, text="Trend\xa0Premium · Subscriber\u2011only\nUnlock this report\xa0— and 25+ daily briefings")
    r.handle_article(c, art3)
    assert got and got[0]["kind"] == "shubhali"


def test_generic_site_title_replaced():
    from monitor import web
    body = "<p>" + "2026-yil yanvar–oktabr oylarida transport xizmatlari koʻrsatildi. " * 6 + "</p>"
    html = ('<html><head><meta property="og:title" content="Rasmiy24 - Latest News and Articles"></head><body>'
            '<h1>Transport xizmatlari 181,9 trillion soʻmga yetdi</h1><div class="article">' + body + '</div></body></html>')
    assert web.extract_article(html)["title"] == "Transport xizmatlari 181,9 trillion soʻmga yetdi"
    html2 = html.replace("<h1>Transport xizmatlari 181,9 trillion soʻmga yetdi</h1>", "")
    t2 = web.extract_article(html2)["title"]
    assert "Latest News" not in t2


def test_source_link_tail_cut():
    from monitor import web
    body = ("Prezident ta'lim sohasidagi o'zgarishlar haqida gapirdi. " * 10 + "\nSource link\nMahalliy\nPublished\non\nBy\n"
            "Milliy statistika qo'mitasi ma'lumotlariga ko'ra, xizmatlar hajmi 39,9 trln so'm.")
    assert "statistika" not in web._cut_tail(body)
