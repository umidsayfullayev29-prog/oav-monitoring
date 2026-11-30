"""30.11: Telegram'ning yangi formatdagi postlari — veb-sahifada ko'rinmaydi, Telegram API orqali o'qiladi."""
import sys
import types
import datetime as dt
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import main, web  # noqa: E402
from monitor.textutil import Matcher  # noqa: E402

UNSUPPORTED = '''<div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="darakchi/146281">
<div class="tgme_widget_message_bubble"><div class="message_media_not_supported_wrap"><div class="message_media_not_supported">
<div class="message_media_not_supported_label">Please open Telegram to view this post</div>
<a class="message_media_view_in_telegram" href="https://t.me/darakchi/146281">VIEW IN TELEGRAM</a></div></div>
<div class="tgme_widget_message_footer"><a class="tgme_widget_message_date" href="https://t.me/darakchi/146281">
<time class="time" datetime="2026-11-30T06:09:52+00:00">06:09</time></a></div></div></div>'''
NORMAL = '''<div class="tgme_widget_message js-widget_message" data-post="darakchi/146280">
<div class="tgme_widget_message_text">80 ёшли ҳайдовчи 12 ёшли ўқувчининг ҳаётига якун ясади</div>
<time class="time" datetime="2026-11-30T05:53:44+00:00">05:53</time></div>'''


def test_parse_tg_marks_unsupported():
    posts = {p["post"]: p for p in web.parse_tg(UNSUPPORTED + NORMAL)}
    assert posts["darakchi/146281"]["unsupported"] is True and posts["darakchi/146281"]["text"] == ""
    assert posts["darakchi/146280"]["unsupported"] is False


def _run():
    main.Telegram.send = lambda self, text, **k: 1     # testda haqiqiy xabar yuborilmaydi
    r = main.Run.__new__(main.Run)
    r.meta, r.checked, r.stats, r.errors = {}, {}, {}, {}
    r.kw = Matcher(yaml.safe_load((Path(__file__).resolve().parent.parent / "config/keywords.yml").read_text("utf-8")))
    r.tg_unsupported = {"darakchi": [146281, 146282]}
    r.ai_queue = []
    r.src = {}
    return r


def test_no_session_counts_unread(monkeypatch):
    for k in ("TG_SESSION_MONITOR", "TG_API_ID", "TG_API_HASH"):
        monkeypatch.delenv(k, raising=False)
    r, out = _run(), []
    r.tg_fill_unsupported(set(), out)
    assert out == [] and len(r.meta["tg_yangi"]["miss"]) == 2


def test_reads_via_api_and_finds_keyword(monkeypatch):
    monkeypatch.setenv("TG_SESSION_MONITOR", "x")
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")
    d = dt.datetime(2026, 11, 30, 6, 9, tzinfo=dt.timezone.utc)
    msgs = [types.SimpleNamespace(id=146281, date=d, entities=None, media=None,
                                  message="Ўзбекистонда 4 мингдан ортиқ ҳайдовчи 12 баллдан зиёд жарима баллини тўплади\n"
                                          "Миллий статистика қўмитаси маълумотларига кўра, ..."),
            None]                                      # 146282 — o'chirilgan

    class FakeClient:
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def is_user_authorized(self): return True
        def get_messages(self, chan, ids): return msgs
        def disconnect(self): pass

    import telethon.sync
    import telethon.sessions
    monkeypatch.setattr(telethon.sync, "TelegramClient", FakeClient)
    monkeypatch.setattr(telethon.sessions, "StringSession", lambda s: s)
    monkeypatch.setattr(main.Run, "tg_outlet", lambda self, c: "darakchi.uz")
    r, out = _run(), []
    r.tg_fill_unsupported(set(), out)
    assert len(out) == 1 and out[0]["url"] == "https://t.me/darakchi/146281"
    assert out[0]["title"].startswith("Ўзбекистонда 4 мингдан ортиқ ҳайдовчи")
    assert r.meta["tg_yangi"]["oqildi"] == 1 and r.meta["tg_yangi"]["miss"] == []
    assert r.is_checked("https://t.me/darakchi/146282")      # o'chirilgani qayta so'ralmaydi


def test_invalid_session_is_reported(monkeypatch):
    monkeypatch.setenv("TG_SESSION_MONITOR", "x")
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")

    class Unauth:
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def is_user_authorized(self): return False
        def disconnect(self): pass

    import telethon.sync
    import telethon.sessions
    monkeypatch.setattr(telethon.sync, "TelegramClient", Unauth)
    monkeypatch.setattr(telethon.sessions, "StringSession", lambda s: s)
    r, out = _run(), []
    r.tg_fill_unsupported(set(), out)
    assert "yaroqsiz" in r.errors["telegram-api"] and len(r.meta["tg_yangi"]["miss"]) == 2
    assert r.meta["tg_yangi"]["warned"] == main.NOW.strftime("%Y-%m-%d")


def test_broken_session_string_does_not_crash(monkeypatch):
    monkeypatch.setenv("TG_SESSION_MONITOR", "buzuq-satr")
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")
    r, out = _run(), []
    r.tg_fill_unsupported(set(), out)          # haqiqiy telethon: ValueError ushlanadi
    assert "telegram-api" in r.errors and len(r.meta["tg_yangi"]["miss"]) == 2
