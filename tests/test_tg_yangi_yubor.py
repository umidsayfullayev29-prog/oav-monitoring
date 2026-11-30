"""Orqaga topilmalari asosiy monitoring bilan solishtiriladi — takror kanalga ketmaydi."""
import json
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from monitor import main  # noqa: E402


def rec(url, title, outlet, date, nums=(), links=(), kind="aniq", found_at="2026-11-12T12:00:00+05:00", **kw):
    r = dict(k=main.h(url), tk=main.title_key(title), url=url, title=title, outlet=outlet, date=date,
             nums=list(nums), links=list(links), kind=kind, layer="Telegram" if "t.me" in url else "sayt",
             source=outlet, found_at=found_at, lang="tg" if "t.me" in url else "uz")
    r.update(kw)
    return r


def test_dedup_against_main_monitoring(monkeypatch, tmp_path, capsys):
    (tmp_path / "bf").mkdir()
    site = rec("https://darakchi.uz/uz/123456", "Ishsizlik darajasi 4,9 foizga tushdi", "darakchi.uz",
               "2026-11-12T10:00:00+05:00", nums=["4.9", "1.3", "38.1"], found_at="2026-11-25T10:00:00+05:00")
    (tmp_path / "found.jsonl").write_text(json.dumps(site) + "\n", "utf-8")
    old = rec("https://t.me/darakchi/146000", "Eski topilma", "darakchi.uz", "2026-11-05T10:00:00+05:00")
    (tmp_path / "bf" / "p1.jsonl").write_text(json.dumps(old) + "\n", "utf-8")
    new = [
        # shu nashrning kanalga ketgan sayt maqolasi bilan bir xil (havola + raqamlar)
        rec("https://t.me/darakchi/146100", "Ишсизлик даражаси 4,9 фоизга тушди", "darakchi.uz",
            "2026-11-12T10:05:00+05:00", nums=["4.9", "1.3", "38.1"], links=["https://darakchi.uz/uz/123456"]),
        # yangi xabar — kanalga
        rec("https://t.me/darakchi/146200", "Тошкентда янги корхоналар сони 12 мингдан ошди", "darakchi.uz",
            "2026-11-14T10:00:00+05:00", nums=["12", "8.7"]),
        # oldin topilgan (havolasi ma'lum)
        rec("https://t.me/darakchi/146000", "Eski topilma", "darakchi.uz", "2026-11-05T10:00:00+05:00"),
        # shubhali — kanalga emas
        rec("https://t.me/darakchi/146300", "Qo'shnida aholi o'sdi", "darakchi.uz",
            "2026-11-15T10:00:00+05:00", kind="shubhali"),
    ]
    (tmp_path / "bf" / "tg_yangi.jsonl").write_text("\n".join(json.dumps(x) for x in new) + "\n", "utf-8")
    monkeypatch.setattr(main, "DATA", tmp_path)
    monkeypatch.setattr(sys, "argv", ["tg_yangi_yubor.py", "dry"])
    runpy.run_path(str(ROOT / "tools/tg_yangi_yubor.py"))
    rep = (tmp_path / "tg_yangi_report.md").read_text("utf-8")
    assert "Kanalga yuboriladi: **1**" in rep
    assert "t.me/darakchi/146200" in rep.split("## Kanalga yuboriladi")[1].split("##")[0]
    assert "https://t.me/darakchi/146100 ↔ https://darakchi.uz/uz/123456" in rep
    assert "oldin topgan (havola/sarlavha): 1" in rep
    assert "Tekshirish kerak (kanalga emas): 1" in rep
