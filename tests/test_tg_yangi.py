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


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_real_queue(monkeypatch, tmp_path):
    """Testlar repodagi haqiqiy orqaga ro'yxatini (data/tg_yangi_queue.json) o'qimasin."""
    monkeypatch.setattr(main.Run, "RESOLVE_FROM", 0)     # testda nom aniqlash vaqt cheklovisiz
    monkeypatch.setattr(main, "ORQAGA_Q", tmp_path / "yoq.json")
    monkeypatch.setattr(main, "ORQAGA_DONE", tmp_path / "yoq_done.txt")
    monkeypatch.setattr(main, "ORQAGA_OUT", tmp_path / "bf" / "yoq.jsonl")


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

    resolved = []

    class FakeClient:
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def is_user_authorized(self): return True
        def get_input_entity(self, c):
            from telethon.tl.types import InputPeerChannel
            resolved.append(c)
            return InputPeerChannel(1004770755, 777)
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
    assert r.meta["tg_peers"]["darakchi"] == [1004770755, 777] and resolved == ["darakchi"]
    # keyingi safar kanal nomi qayta aniqlanmaydi (kesh)
    r.tg_unsupported = {"darakchi": [146283]}
    r.tg_fill_unsupported(set(), out)
    assert resolved == ["darakchi"]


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


def test_orqaga_reads_queue_and_writes_bf(monkeypatch, tmp_path):
    import json as _json
    monkeypatch.setenv("TG_SESSION_MONITOR", "x")
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")
    q = tmp_path / "q.json"
    q.write_text(_json.dumps({"ids": {"darakchi": [[146100, "2026-11-12T10:00:00+05:00"],
                                                    [146101, "2026-11-12T11:00:00+05:00"]]}}), "utf-8")
    monkeypatch.setattr(main, "ORQAGA_Q", q)
    monkeypatch.setattr(main, "ORQAGA_DONE", tmp_path / "done.txt")
    monkeypatch.setattr(main, "ORQAGA_OUT", tmp_path / "bf" / "tg_yangi.jsonl")
    d = dt.datetime(2026, 11, 12, 5, 0, tzinfo=dt.timezone.utc)
    msgs = {146100: types.SimpleNamespace(id=146100, date=d, entities=None, media=None,
                                          message="Ишсизлик даражаси пасайди\\nМиллий статистика қўмитаси маълумотларига кўра ..."),
            146101: types.SimpleNamespace(id=146101, date=d, entities=None, media=None, message="Ob-havo: ertaga yomg'ir")}

    resolved = []

    class FakeClient:
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def is_user_authorized(self): return True
        def get_input_entity(self, c):
            from telethon.tl.types import InputPeerChannel
            resolved.append(c)
            return InputPeerChannel(1004770755, 777)
        def get_messages(self, chan, ids): return [msgs.get(i) for i in ids]
        def disconnect(self): pass

    import telethon.sync
    import telethon.sessions
    monkeypatch.setattr(telethon.sync, "TelegramClient", FakeClient)
    monkeypatch.setattr(telethon.sessions, "StringSession", lambda s: s)
    monkeypatch.setattr(main.Run, "tg_outlet", lambda self, c: "darakchi.uz")
    r, out = _run(), []
    r.tg_unsupported = {}
    r.tg_fill_unsupported(set(), out)
    assert out == []                                            # orqaga topilmalari kanal oqimiga tushmaydi
    lines = (tmp_path / "bf" / "tg_yangi.jsonl").read_text("utf-8").splitlines()
    assert len(lines) == 1 and _json.loads(lines[0])["url"] == "https://t.me/darakchi/146100"
    assert (tmp_path / "done.txt").read_text().split() == ["darakchi/146100", "darakchi/146101"]
    # ikkinchi marta — hech narsa qolmagan
    assert r._orqaga_pending() == {}


def test_real_telethon_client_in_worker_thread(monkeypatch):
    """30.11 xatosi: Telegram qatlami ThreadPoolExecutor ichida — haqiqiy Telethon mijozi yaratilishi kerak."""
    from concurrent.futures import ThreadPoolExecutor
    from telethon.sessions import StringSession
    from telethon.crypto import AuthKey
    ss = StringSession()
    ss.set_dc(2, "149.154.167.51", 443)
    ss.auth_key = AuthKey(b"\0" * 256)          # soxta, lekin to'g'ri formatdagi sessiya satri
    monkeypatch.setenv("TG_SESSION_MONITOR", ss.save())
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")
    import telethon.network.mtprotosender as mps
    seen = {}

    async def no_network(self, *a, **k):     # tarmoqqa chiqmaymiz: Telethon'ning sinxron o'rami (loop) ishlaydi
        seen["ok"] = True
        raise ConnectionError("sinov: tarmoq yo'q")

    monkeypatch.setattr(mps.MTProtoSender, "connect", no_network)
    r, out = _run(), []
    with ThreadPoolExecutor(1) as ex:
        ex.submit(r.tg_fill_unsupported, set(), out).result()
    assert seen.get("ok"), r.errors
    assert "event loop" not in r.errors.get("telegram-api", "")


def test_floodwait_pauses_api_without_alarm(monkeypatch):
    monkeypatch.setenv("TG_SESSION_MONITOR", "x")
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")
    from telethon.errors import FloodWaitError
    calls = []

    class Flood:
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def is_user_authorized(self): return True
        def get_input_entity(self, c):
            calls.append(c)
            raise FloodWaitError(request=None, capture=49)
        def disconnect(self): pass

    import telethon.sync
    import telethon.sessions
    monkeypatch.setattr(telethon.sync, "TelegramClient", Flood)
    monkeypatch.setattr(telethon.sessions, "StringSession", lambda s: s)
    r, out = _run(), []
    r.tg_fill_unsupported(set(), out)
    assert r.meta["tg_resolve_pause"] > main.NOW.timestamp()          # cheklov faqat nom aniqlashga
    assert "telegram-api" not in r.errors and "warned" not in r.meta["tg_yangi"]     # xabar yo'q
    r2 = _run()
    r2.meta = r.meta
    r2.tg_fill_unsupported(set(), out)          # cheklov vaqtida nom qayta aniqlanmaydi
    assert calls == ["darakchi"]


def _rich_msg(msg_id, part=False):
    from telethon.tl import types as T
    rm = T.RichMessage(blocks=[
        T.PageBlockTitle(text=T.TextPlain("Ишсизлик даражаси 4,9 фоизга тушди")),
        T.PageBlockParagraph(text=T.TextConcat([
            T.TextPlain("Миллий статистика қўмитаси "),
            T.TextBold(T.TextPlain("маълумотларига кўра")),
            T.TextPlain(", 2026 йил 9 ойида ... "),
            T.TextUrl(T.TextPlain("батафсил"), url="https://darakchi.uz/uz/123456", webpage_id=0)])),
        T.PageBlockPhoto(photo_id=1, caption=T.PageCaption(text=T.TextPlain("Сурат: архив"),
                                                           credit=T.TextEmpty())),
    ], photos=[], documents=[], part=part)
    return types.SimpleNamespace(id=msg_id, date=dt.datetime(2026, 11, 30, 6, 9, tzinfo=dt.timezone.utc),
                                 message="", entities=None, media=None, rich_message=rm)


def test_rich_text_blocks():
    text, links = main.rich_text(_rich_msg(1).rich_message)
    assert text.split("\n")[0] == "Ишсизлик даражаси 4,9 фоизга тушди"
    assert "Миллий статистика қўмитаси маълумотларига кўра, 2026 йил 9 ойида ... батафсил" in text
    assert "Сурат: архив" in text and links == ["https://darakchi.uz/uz/123456"]


def test_rich_message_found_via_api(monkeypatch):
    monkeypatch.setenv("TG_SESSION_MONITOR", "x")
    monkeypatch.setenv("TG_API_ID", "1")
    monkeypatch.setenv("TG_API_HASH", "h")

    class FakeClient:
        def __init__(self, *a, **k): pass
        def connect(self): pass
        def is_user_authorized(self): return True
        def get_input_entity(self, c):
            from telethon.tl.types import InputPeerChannel
            return InputPeerChannel(1, 2)
        def get_messages(self, chan, ids): return [_rich_msg(i) for i in ids]
        def disconnect(self): pass

    import telethon.sync
    import telethon.sessions
    monkeypatch.setattr(telethon.sync, "TelegramClient", FakeClient)
    monkeypatch.setattr(telethon.sessions, "StringSession", lambda s: s)
    monkeypatch.setattr(main.Run, "tg_outlet", lambda self, c: "darakchi.uz")
    r, out = _run(), []
    r.tg_fill_unsupported(set(), out)
    assert len(out) == 2 and out[0]["title"] == "Ишсизлик даражаси 4,9 фоизга тушди"
    assert "https://darakchi.uz/uz/123456" in out[0]["links"]
