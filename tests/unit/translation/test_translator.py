from unittest.mock import AsyncMock, MagicMock, patch
from trbc.translation.translator import Translator


def _response(text):
    r = MagicMock()
    r.content = [MagicMock(text=text)]
    return r


async def test_translate_returns_translated_text():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(return_value=_response("Hola mundo"))
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        result = await translator.translate("Hello world")

    assert result == "Hola mundo"


async def test_translate_sends_correct_model_and_system():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=_response("Buenos días"))
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("Good morning")

    kwargs = mock_create.call_args.kwargs
    assert kwargs["model"] == "claude-haiku-4-5"
    assert "Spanish" in kwargs["system"]


async def test_translate_includes_source_text_in_final_user_message():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(return_value=_response("Gracias"))
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("Thank you")

    messages = mock_create.call_args.kwargs["messages"]
    assert messages[-1] == {"role": "user", "content": "Thank you"}


async def test_prior_turns_are_sent_as_rolling_context():
    """The second call should carry the first (English → translation) pair as context."""
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(side_effect=[_response("uno"), _response("dos")])
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("one")
        await translator.translate("two")

    messages = mock_create.call_args.kwargs["messages"]
    assert messages == [
        {"role": "user", "content": "one"},
        {"role": "assistant", "content": "uno"},
        {"role": "user", "content": "two"},
    ]


async def test_context_window_is_bounded():
    """History never exceeds _CONTEXT_TURNS pairs (oldest turns fall off)."""
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(side_effect=[_response(f"t{i}") for i in range(6)])
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        for i in range(6):
            await translator.translate(f"s{i}")

    messages = mock_create.call_args.kwargs["messages"]
    # _CONTEXT_TURNS prior pairs (2 msgs each) + the final user line.
    assert len(messages) == 2 * Translator._CONTEXT_TURNS + 1
    assert messages[-1] == {"role": "user", "content": "s5"}
    assert messages[0]["role"] == "user"  # always starts with a user turn


async def test_empty_translation_is_not_added_to_context():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(side_effect=[_response(""), _response("hola")])
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("(noise)")
        await translator.translate("hi")

    messages = mock_create.call_args.kwargs["messages"]
    assert messages == [{"role": "user", "content": "hi"}]  # empty turn dropped


async def test_meta_response_is_discarded_and_not_kept_as_context():
    """A model reply that addresses the operator instead of translating must be
    blanked (never spoken) and must not enter the rolling context."""
    meta = "I'm ready to translate the next line. Please provide the final user line."
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(side_effect=[_response(meta), _response("hola")])
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        first = await translator.translate("Jesus asked him,")
        await translator.translate("hi")

    assert first == ""  # meta-response blanked
    # The blanked turn was not added to context — second call carries no history.
    messages = mock_create.call_args.kwargs["messages"]
    assert messages == [{"role": "user", "content": "hi"}]


async def test_strips_label_and_quote_wrappers():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(
            return_value=_response('Traducción: "Hola mundo"')
        )
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        result = await translator.translate("Hello world")

    assert result == "Hola mundo"  # label + surrounding quotes stripped


async def test_spanish_meta_response_is_discarded():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(
            return_value=_response("Estoy listo para traducir. Proporciona el texto.")
        )
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        result = await translator.translate("...")

    assert result == ""


async def test_genuine_translation_is_not_mistaken_for_meta():
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_cls.return_value.messages.create = AsyncMock(
            return_value=_response("Jesús le preguntó, ¿cuál es tu nombre?")
        )
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        result = await translator.translate("Jesus asked him, what is your name?")

    assert result == "Jesús le preguntó, ¿cuál es tu nombre?"


async def test_long_gap_clears_context(monkeypatch):
    """A silence longer than _RESET_AFTER_S resets the rolling window."""
    import trbc.translation.translator as mod

    clock = {"t": 1000.0}
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock["t"])

    with patch("anthropic.AsyncAnthropic") as mock_cls:
        mock_create = AsyncMock(side_effect=[_response("uno"), _response("dos")])
        mock_cls.return_value.messages.create = mock_create
        translator = Translator(target_language="Spanish", model="claude-haiku-4-5")
        await translator.translate("one")
        clock["t"] += Translator._RESET_AFTER_S + 1  # long silence
        await translator.translate("two")

    messages = mock_create.call_args.kwargs["messages"]
    assert messages == [{"role": "user", "content": "two"}]  # context was cleared
