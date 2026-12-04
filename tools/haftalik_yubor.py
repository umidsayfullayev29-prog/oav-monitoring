"""Haftalik hisobotni hozir egasiga (TG_CHAT_ID) yuborish. Tekshiruvlar jurnali bu yerda yo'q — o'sha qator chiqmaydi."""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import main  # noqa
from monitor.telegram import Telegram  # noqa
r = main.Run.__new__(main.Run)
r.found_path, r.meta = main.DATA / "found.jsonl", {}
text = "\n".join(r.weekly_lines(main.NOW))
mid = Telegram(os.environ["TG_BOT_TOKEN"], os.environ["TG_CHAT_ID"]).send(text, silent=False, preview=False)
print("YUBORILDI" if isinstance(mid, int) and mid > 0 else f"YUBORILMADI {mid}")
print(text)
