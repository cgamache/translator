import asyncio


class Orchestrator:
    def __init__(self, capture, chunker, stt, pipelines):
        self._capture = capture
        self._chunker = chunker
        self._stt = stt
        self._pipelines = pipelines

    async def run(self) -> None:
        capture_queue: asyncio.Queue = asyncio.Queue(maxsize=50)
        chunk_queue: asyncio.Queue = asyncio.Queue(maxsize=10)
        pipeline_queues = [asyncio.Queue(maxsize=10) for _ in self._pipelines]

        self._capture.start()
        try:
            await asyncio.gather(
                self._run_chunker(capture_queue, chunk_queue),
                self._transcription_loop(chunk_queue, pipeline_queues),
                *[p.run(q) for p, q in zip(self._pipelines, pipeline_queues)],
            )
        finally:
            self._capture.stop()

    async def _run_chunker(self, capture_queue, chunk_queue) -> None:
        await self._chunker.process(capture_queue, chunk_queue)
        await chunk_queue.put(None)

    async def _transcription_loop(self, chunk_queue, pipeline_queues) -> None:
        while True:
            chunk = await chunk_queue.get()
            if chunk is None:
                break
            text = await self._stt.transcribe(chunk)
            if text:
                for q in pipeline_queues:
                    await q.put(text)
        for q in pipeline_queues:
            await q.put(None)
