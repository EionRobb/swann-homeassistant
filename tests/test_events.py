"""Event snapshots, explicit resets, connection loss and cancellation."""

import asyncio
import importlib.util
from contextlib import suppress
from pathlib import Path
from unittest.mock import AsyncMock

FILE = Path(__file__).parents[1] / "custom_components/swann_local/events.py"
SPEC = importlib.util.spec_from_file_location("swann_local_events_test", FILE)
events = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(events)


def snapshot(*channels):
    return {"reader_id": 5, "sequence": 118, "lap_number": 370,
            "alarm_list": [{"channel_alarm": list(channels)}]}


def test_initial_false_and_combined_ai_are_distinct():
    data = snapshot({"channel": "CH7", "motion_alarm": False,
                     "int_alarm": {"int_subtype": "pd_vd", "alarm_val": True}},
                    {"channel": "CH2", "motion_alarm": "false"},
                    {"channel": "CH0", "motion_alarm": True})
    assert events.alarm_states(data) == {(7, "motion"): False, (7, "pd_vd"): True}
    assert events.alarm_states({"alarm_list": None}) == {}


def test_live_camera_health_does_not_assume_missing_fields_mean_healthy():
    data = snapshot({"channel": "CH1", "videoloss": False,
                     "camera_connect_status": {"connect_status": "Online"}},
                    {"channel": "CH2", "videoloss": True,
                     "camera_connect_status": {"connect_status": "Offline"}},
                    {"channel": "CH7"})
    assert events.channel_health(data) == ({1: True, 2: False}, {1: False, 2: True})
    assert events.channel_health({}) == ({}, {})


def test_changes_resets_and_disconnect_clear_stale_states():
    async def exercise():
        client = AsyncMock()
        client._post_event_subscription.return_value = snapshot(
            {"channel": "CH1", "motion_alarm": False})
        replies = iter([
            snapshot({"channel": "CH1", "motion_alarm": True}),
            snapshot(),  # Missing state must not falsely clear an active alarm.
            snapshot({"channel": "CH1", "motion_alarm": False}),
        ])
        async def post(*args, **kwargs):
            assert kwargs["data"]["reader_id"] == 5
            try:
                return next(replies), {}
            except StopIteration:
                raise OSError("connection lost") from None
        client._post.side_effect = post
        feed = events.SwannEvents(lambda: client)
        seen = []
        disconnected = asyncio.Event()
        def changed():
            seen.append((feed.connected, dict(feed.states)))
            if len(seen) > 1 and not feed.connected:
                disconnected.set()
        feed.subscribe(changed)
        task = asyncio.create_task(feed.run())
        try:
            async with asyncio.timeout(3):
                await disconnected.wait()
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        assert seen == [(True, {(1, "motion"): False}),
                        (True, {(1, "motion"): True}),
                        (True, {(1, "motion"): False}), (False, {})]
        client.close.assert_awaited_once()
    asyncio.run(exercise())


def test_unload_cancels_blocked_poll_and_closes_session():
    async def exercise():
        client = AsyncMock()
        client._post_event_subscription.return_value = snapshot(
            {"channel": "CH1", "motion_alarm": True})
        started = asyncio.Event()
        async def post(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()
        client._post.side_effect = post
        feed = events.SwannEvents(lambda: client)
        task = asyncio.create_task(feed.run())
        async with asyncio.timeout(2):
            await started.wait()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        assert not feed.connected
        assert feed.states == {}
        client.close.assert_awaited_once()
    asyncio.run(exercise())
