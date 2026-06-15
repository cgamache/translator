import asyncio
import logging

logger = logging.getLogger(__name__)


def put_drop_oldest(queue: asyncio.Queue, item, *, label: str = "item") -> None:
    """Enqueue ``item``, discarding the oldest entry if the queue is full.

    Keeps a real-time pipeline live: when a consumer falls behind, we drop
    stale data instead of blocking the producer. Blocking would back up the
    whole chain (audio capture → STT → translation) and make the listener hear
    audio that is many seconds — eventually minutes — behind the speaker.
    """
    while True:
        try:
            queue.put_nowait(item)
            return
        except asyncio.QueueFull:
            try:
                queue.get_nowait()  # discard the oldest, then retry
                logger.info("Pipeline behind — dropped stale %s to stay live", label)
            except asyncio.QueueEmpty:
                pass
