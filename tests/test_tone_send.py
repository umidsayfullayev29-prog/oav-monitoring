import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import main, ai  # noqa: E402


class FakeTG:
    log = []

    def __init__(self, token, chat):
        self.chat = chat

    def send(self, text, silent=False, preview_url=None):
        FakeTG.log.append((self.chat, text))
        return 1


def _rec(k, title, kind="aniq", why=None):
    r = {"k": k, "tk": k, "url": f"https://kun.uz/news/{k}", "title": title, "source": "kun.uz", "keyword": "x",
         "kind": kind, "snippet": "matn", "layer": "Sayt", "date": None, "found_at": "2026-12-11T10:00:00+05:00",
         "lang": "uz", "img": "", "nums": [], "links": [], "outlet": "kun.uz"}
    if why:
        r["why"] = why
    return r


def test_negative_goes_to_owner_and_reasons(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "Telegram", FakeTG)
    monkeypatch.setattr(main, "ARCHIVE_CHAT", "CH")
    monkeypatch.setattr(main, "DATA", tmp_path)
    monkeypatch.setattr(main.time, "sleep", lambda x: None)
    monkeypatch.setenv("TG_CHAT_ID", "DM")
    monkeypatch.setenv("GEMINI_OHANG_KEY", "x")
    monkeypatch.setattr(ai, "generate", lambda body, s=None, t=60, key=None: {"negativ": [{"i": 0, "sabab": "raqamlarga shubha"}]})
    run = main.Run.__new__(main.Run)
    run.new_found, run.recent, run.found_keys, run.meta = [], [], set(), {}
    run.pending = [_rec("a", "Statistika raqamlari shubhali"), _rec("b", "Oddiy xabar"),
                   _rec("c", "Qarz", kind="shubhali", why="Mavzu davlat qarzi — tekshiring")]
    run.tg_prefer = set()
    FakeTG.log = []
    run.send()
    ch = [t for c, t in FakeTG.log if c == "CH"]
    dm = [t for c, t in FakeTG.log if c == "DM"]
    assert len(ch) == 2 and len(dm) == 1 and "Mavzu davlat qarzi" in dm[0]
    assert len(run.meta["tone_pending"]) == 3
    run.tone_check()
    dm = [t for c, t in FakeTG.log if c == "DM"]
    assert len(dm) == 2 and "Negativ" in dm[1] and "raqamlarga shubha" in dm[1] and "kanalga yuborilgan" in dm[1]
    assert run.meta["tone_pending"] == []
    assert (tmp_path / "negativ.jsonl").read_text().count("raqamlarga shubha") == 1
    # 75 daqiqa o'tmagan — qayta so'ralmaydi
    run.meta["tone_pending"] = [run.meta.get("x") or {"title": "t", "snip": "s", "url": "u", "where": "w"}]
    called = []
    monkeypatch.setattr(ai, "generate", lambda *a, **k: called.append(1))
    run.tone_check()
    assert not called
