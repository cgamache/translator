class LanguagePipeline:
    def __init__(self, translator, tts, output):
        self._translator = translator
        self._tts = tts
        self._output = output

    async def process(self, text: str) -> None:
        translation = await self._translator.translate(text)
        pcm = await self._tts.synthesize(translation)
        await self._output.play(pcm)

    async def run(self, queue) -> None:
        while True:
            text = await queue.get()
            if text is None:
                break
            await self.process(text)
