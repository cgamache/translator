import openai


class TTSEngine:
    SAMPLE_RATE = 24000  # tts-1 with pcm format outputs 24kHz mono int16

    def __init__(self, voice: str = "nova"):
        self._client = openai.AsyncOpenAI()
        self._voice = voice

    async def synthesize(self, text: str) -> bytes:
        response = await self._client.audio.speech.create(
            model="tts-1",
            voice=self._voice,
            input=text,
            response_format="pcm",
        )
        return await response.aread()
