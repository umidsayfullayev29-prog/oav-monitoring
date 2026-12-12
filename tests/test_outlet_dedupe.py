import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import main  # noqa: E402


def _run():
    r = main.Run.__new__(main.Run)
    r.found_keys, r.new_found, r.recent, r.pending, r.alt_queue, r.stats = set(), [], [], [], [], {}
    return r


def _add(r, url, outlet):
    return r.add_found(url=url, title="Энг кўп туғилиш қайд этилган туман ва шаҳарлар ТОП-10 талиги",
                       source=url.split("/")[3], keyword="Миллий статистика қўмитаси", kind="aniq", snip="",
                       date=None, layer="Telegram", outlet=outlet)


def test_same_title_other_channel_is_separate_outlet():
    r = _run()
    assert _add(r, "https://t.me/diyor24uz/100", "diyor24.uz")
    assert _add(r, "https://t.me/u_generalissimus/30829", "u_generalissimus")   # boshqa kanal — alohida chiqish
    assert not _add(r, "https://t.me/u_generalissimus/30830", "u_generalissimus")  # shu kanalda takror
    assert len(r.pending) == 2
