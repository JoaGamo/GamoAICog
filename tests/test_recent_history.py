"""Recent-history fetch and prompt injection."""

import sys
sys.path.insert(0, "/home/hermes/GamoAICog")

from gamoaicog.cog import GamoAICog

from unittest.mock import MagicMock


class FakeMessage:
    def __init__(self, mid, author_id, author_name, content, is_bot=False, webhook=None):
        self.id = mid
        self.author = MagicMock(id=author_id, display_name=author_name, bot=is_bot)
        self.webhook_id = webhook
        self.content = content
        self.channel = MagicMock()


class FakeHistory:
    def __init__(self, messages):
        self._messages = messages  # Discord returns newest-first

    async def __aiter__(self):
        for msg in self._messages:
            yield msg


def _fresh_cog():
    return object.__new__(GamoAICog)


async def test_recent_history_skips_bots_webhooks_and_empty_and_trigger():
    cog = _fresh_cog()
    source = FakeMessage(100, 555, "Joaco", "¿esto sigue ahí?")
    hist = FakeHistory([
        FakeMessage(99, 555, "Joaco", "segundo mensaje"),
        FakeMessage(98, 777, "Maria", ""),
        FakeMessage(97, 888, "Botito", "spam", is_bot=True),
        FakeMessage(96, 999, "Carlos", "primer mensaje", webhook=1),
        FakeMessage(95, 111, "Diego", "hace frío"),
        FakeMessage(94, 222, "Ana", "hola"),
    ])
    source.channel.history = MagicMock(return_value=hist)
    recent = await cog._recent_history(source, limit=10)
    assert recent == [
        "[@Ana|222] hola",
        "[@Diego|111] hace frío",
        "[@Joaco|555] segundo mensaje",
    ], recent


async def test_recent_history_returns_oldest_first():
    cog = _fresh_cog()
    source = FakeMessage(100, 555, "Joaco", "trigger")
    hist = FakeHistory([
        FakeMessage(50, 222, "Ana", "hola"),
        FakeMessage(49, 111, "Diego", "adios"),
    ])
    source.channel.history = MagicMock(return_value=hist)
    recent = await cog._recent_history(source, limit=10)
    assert recent == ["[@Diego|111] adios", "[@Ana|222] hola"]


async def test_recent_history_fails_soft_on_exception():
    cog = _fresh_cog()
    source = FakeMessage(100, 555, "Joaco", "trigger")
    source.channel.history = MagicMock(side_effect=RuntimeError("boom"))
    assert await cog._recent_history(source) == []


def test_system_prompt_includes_recent_in_chronological_order():
    cog = _fresh_cog()
    prompt = cog._system_prompt("mem", "grem", ["[@Ana|222] hola", "[@Diego|111] hace frío"])
    assert "Últimos mensajes del canal" in prompt
    assert prompt.index("[@Ana|222] hola") < prompt.index("[@Diego|111] hace frío")
    assert "mem" in prompt and "grem" in prompt


def test_system_prompt_omits_recent_when_empty():
    cog = _fresh_cog()
    prompt = cog._system_prompt("", "", [])
    assert "Últimos mensajes" not in prompt