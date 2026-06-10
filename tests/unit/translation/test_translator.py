from unittest.mock import AsyncMock, MagicMock, patch
from trbc.translation.translator import Translator


async def test_translate_returns_translated_text():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Hola mundo")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(return_value=mock_response)
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        result = await translator.translate("Hello world")

    assert result == "Hola mundo"


async def test_translate_sends_correct_model_and_system():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Buenos días")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("Good morning")

    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "claude-haiku-4-5"
    assert "Spanish" in kwargs["system"]


async def test_translate_includes_source_text_in_user_message():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Gracias")]

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=mock_response)
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("Thank you")

    messages = mock_create.call_args.kwargs["messages"]
    assert messages[0]["content"] == "Thank you"
