import asyncio

from trbc.pipeline.queues import put_drop_oldest


def test_put_when_not_full_keeps_everything():
    q: asyncio.Queue = asyncio.Queue(maxsize=3)
    put_drop_oldest(q, "a")
    put_drop_oldest(q, "b")
    assert q.get_nowait() == "a"
    assert q.get_nowait() == "b"


def test_drops_oldest_when_full():
    q: asyncio.Queue = asyncio.Queue(maxsize=2)
    put_drop_oldest(q, "a")
    put_drop_oldest(q, "b")
    put_drop_oldest(q, "c")  # full → "a" is discarded
    assert q.qsize() == 2
    assert q.get_nowait() == "b"
    assert q.get_nowait() == "c"


def test_never_blocks_and_always_inserts_newest():
    q: asyncio.Queue = asyncio.Queue(maxsize=1)
    for item in ["a", "b", "c", "d"]:
        put_drop_oldest(q, item)  # would deadlock if it blocked
    assert q.qsize() == 1
    assert q.get_nowait() == "d"  # newest survives
