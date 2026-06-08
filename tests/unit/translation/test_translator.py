import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from trbc.translation.translator import Translator


@pytest.fixture
def prompt_file(tmp_path):
    p = tmp_path / "system_es.txt"
    p.write_text("Translate English to Spanish.")
    return p


async def test_translate_returns_translated_text(prompt_file):
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Hola mundo")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(return_value=mock_response)
        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt_file)
        result = await translator.translate("Hello world")

    assert result == "Hola mundo"


async def test_translate_sends_correct_model_and_system(prompt_file):
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Buenos días")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt_file)
        await translator.translate("Good morning")

    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "claude-haiku-4-5"
    assert kwargs["system"] == "Translate English to Spanish."


async def test_translate_includes_source_text_in_user_message(prompt_file):
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Gracias")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(model="claude-haiku-4-5", system_prompt_path=prompt_file)
        await translator.translate("Thank you")

    messages = mock_create.call_args.kwargs["messages"]
    assert any("Thank you" in str(m) for m in messages)
