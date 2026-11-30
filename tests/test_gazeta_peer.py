"""30.11: gazeta kanal manzilini saqlaydi — har soat ResolveUsername qilinmaydi."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import gazeta  # noqa: E402
from telethon.tl.types import InputPeerChannel  # noqa: E402


class FakeClient:
    def __init__(self):
        self.calls = 0

    async def get_input_entity(self, name):
        self.calls += 1
        return InputPeerChannel(1234567, 987654321)


def test_open_channel_caches_peer():
    st, cl = {}, FakeClient()
    e1 = asyncio.run(gazeta.open_channel(cl, st))
    e2 = asyncio.run(gazeta.open_channel(cl, st))
    assert cl.calls == 1 and st["peer"] == [1234567, 987654321]
    assert isinstance(e2, InputPeerChannel) and e2.channel_id == e1.channel_id
