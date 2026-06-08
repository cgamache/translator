from pathlib import Path
import anthropic


class Translator:
    _MAX_TOKENS = 1024

    def __init__(self, model: str, system_prompt_path: Path):
        self._client = anthropic.AsyncAnthropic()
        self._model = model
        self._system_prompt = Path(system_prompt_path).read_text()

    async def translate(self, text: str) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=self._MAX_TOKENS,
            system=self._system_prompt,
            messages=[{"role": "user", "content": text}],
        )
        return response.content[0].text if response.content else ""
