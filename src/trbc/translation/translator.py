import anthropic


class Translator:
    _MAX_TOKENS = 1024

    def __init__(self, target_language: str, model: str = "claude-haiku-4-5-20251001"):
        self._client = anthropic.AsyncAnthropic()
        self._model = model
        self._system_prompt = (
            f"You are a simultaneous interpreter. "
            f"Translate the following spoken English into {target_language}. "
            f"Output only the translation — no explanations, no punctuation changes, "
            f"no commentary."
        )

    async def translate(self, text: str) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=self._MAX_TOKENS,
            system=self._system_prompt,
            messages=[{"role": "user", "content": text}],
        )
        return response.content[0].text if response.content else ""
