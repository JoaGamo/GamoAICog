"""Verify session rotation: idle rotates the transcript id, key stays stable."""

import asyncio
from types import SimpleNamespace
from typing import Any

from gamoaicog.buffer import ChannelManager
from gamoaicog.cog import GamoAICog
from gamoaicog.models import ChatMessage
from gamoaicog.settings import Settings


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_first_turn_uses_initial_rotation():
    manager = ChannelManager(clock=FakeClock(1000.0))

    session_id, session_key = manager.session_ids(7, 1)

    assert session_id == "discord-1-7-r0"
    assert session_key == "discord:1:7"


def test_active_channel_keeps_session_id():
    clock = FakeClock(1000.0)
    manager = ChannelManager(clock=clock, session_idle_seconds=3600.0)
    first_id, _ = manager.session_ids(7, 1)

    clock.now = 1000.0 + 600.0
    second_id, second_key = manager.session_ids(7, 1)

    assert second_id == first_id
    assert second_key == "discord:1:7"


def test_idle_channel_rotates_session_id_but_keeps_key():
    clock = FakeClock(1000.0)
    manager = ChannelManager(clock=clock, session_idle_seconds=3600.0)
    first_id, first_key = manager.session_ids(7, 1)

    clock.now = 1000.0 + 3600.0
    rotated_id, rotated_key = manager.session_ids(7, 1)

    assert rotated_id != first_id
    assert rotated_id.startswith("discord-1-7-r")
    assert rotated_key == first_key == "discord:1:7"


def test_each_rotation_gets_a_unique_suffix():
    clock = FakeClock(1000.0)
    manager = ChannelManager(clock=clock, session_idle_seconds=100.0)
    seen = {manager.session_ids(7, 1)[0]}

    clock.now += 100.0
    seen.add(manager.session_ids(7, 1)[0])
    clock.now += 100.0
    seen.add(manager.session_ids(7, 1)[0])

    assert len(seen) == 3


def test_rotation_drops_stale_passive_buffer():
    clock = FakeClock(1000.0)
    manager = ChannelManager(clock=clock, session_idle_seconds=100.0)
    manager.get(7).buffered.append(SimpleNamespace(message_id=1))
    manager.session_ids(7, 1)

    clock.now += 100.0
    manager.session_ids(7, 1)

    assert manager.get(7).buffered == []


def test_cog_reply_passes_rotated_session_to_hermes_and_retain():
    async def run() -> None:
        class Client:
            def __init__(self) -> None:
                self.calls: list[dict[str, Any]] = []

            async def chat(self, messages, **kwargs):
                self.calls.append(kwargs)
                return "ok"

        class Channel:
            typing = None
            id = 2

            def __init__(self) -> None:
                self.sent: list[str] = []

            async def send(self, text: str) -> None:
                self.sent.append(text)

        class Media:
            async def prepare(self, source):
                return []

        clock = FakeClock(1000.0)
        manager = ChannelManager(clock=clock, session_idle_seconds=100.0)
        client = Client()
        cog: Any = object.__new__(GamoAICog)
        cog._hermes = client
        cog._hermes_vision = client
        cog.settings = Settings(
            llm_endpoint="http://llm.test", llm_api_key="k", reasoning_effort="low"
        )
        cog.manager = manager
        cog._media = Media()

        async def no_recall(_message):
            return "", ""

        retained: list[tuple[Any, str, str | None]] = []

        async def retain(message, reply, session_id=None):
            retained.append((message, reply, session_id))

        cog._recall = no_recall
        cog._retain_turn = retain
        source = SimpleNamespace(channel=Channel())
        message = ChatMessage(
            guild_id=1, channel_id=2, author_id=3, author_name="tester",
            text="hola", message_id=4,
        )

        await cog._reply(source, message)
        first_session_id = client.calls[0]["session_id"]
        first_session_key = client.calls[0]["session_key"]

        clock.now += 100.0
        await cog._reply(source, message)
        second_session_id = client.calls[1]["session_id"]
        second_session_key = client.calls[1]["session_key"]

        assert first_session_id != second_session_id
        assert first_session_key == second_session_key == "discord:1:2"
        assert retained[0][2] == first_session_id
        assert retained[1][2] == second_session_id

    asyncio.run(run())
