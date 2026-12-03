"""Persistent event subscription, isolated from short metadata sessions.

The private HTTP calls are isolated here for the pinned pyswann 0.0.29 API.
Unlike its transition iterator, retain initial false states for HA sensors.
"""

import asyncio
import logging
from collections.abc import Callable

from swann.exceptions import HttpApiError
from swann.http import SwannHttpClient

_LOGGER = logging.getLogger(__name__)


def alarm_states(data: dict) -> dict[tuple[int, str], bool]:
    """Extract only explicit boolean alarm states; absent means unknown."""
    result = {}
    alarms = data.get("alarm_list", [])
    if not isinstance(alarms, list):
        return result
    for alarm in alarms:
        if not isinstance(alarm, dict):
            continue
        channels = alarm.get("channel_alarm", [])
        if not isinstance(channels, list):
            continue
        for item in channels:
            if not isinstance(item, dict):
                continue
            channel = item.get("channel")
            if not isinstance(channel, str) or not channel.startswith("CH"):
                continue
            try:
                number = int(channel[2:])
            except ValueError:
                continue
            if not 1 <= number <= 32:
                continue
            motion = item.get("motion_alarm")
            if isinstance(motion, bool):
                result[number, "motion"] = motion
            intelligent = item.get("int_alarm")
            if isinstance(intelligent, dict):
                kind, active = intelligent.get("int_subtype"), intelligent.get("alarm_val")
                if isinstance(kind, str) and kind and isinstance(active, bool):
                    result[number, kind] = active
    return result


def channel_health(data: dict) -> tuple[dict[int, bool], dict[int, bool]]:
    """Decode explicit connection/video-loss fields in the same event feed."""
    online, loss = {}, {}
    alarms = data.get("alarm_list", [])
    for alarm in alarms if isinstance(alarms, list) else []:
        channels = alarm.get("channel_alarm", []) if isinstance(alarm, dict) else []
        for item in channels if isinstance(channels, list) else []:
            if not isinstance(item, dict):
                continue
            channel = item.get("channel")
            if not isinstance(channel, str) or not channel.startswith("CH"):
                continue
            try:
                number = int(channel[2:])
            except ValueError:
                continue
            if not 1 <= number <= 32:
                continue
            if isinstance(item.get("videoloss"), bool):
                loss[number] = item["videoloss"]
            connection = item.get("camera_connect_status")
            if isinstance(connection, dict):
                state = connection.get("connect_status")
                if isinstance(state, str) and state in {"Online", "Offline", "NotConfigured"}:
                    online[number] = state == "Online"
    return online, loss


class SwannEvents:
    """Reconnect a local event reader and notify subscribers on state changes."""

    def __init__(self, client_factory: Callable[[], SwannHttpClient]) -> None:
        self._factory = client_factory
        self.states: dict[tuple[int, str], bool] = {}
        self.channel_online: dict[int, bool] = {}
        self.video_loss: dict[int, bool] = {}
        self.connected = False
        self._listeners: set[Callable[[], None]] = set()

    def subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def _notify(self) -> None:
        for listener in tuple(self._listeners):
            listener()

    async def _heartbeat(self, client: SwannHttpClient) -> None:
        while True:
            await asyncio.sleep(15)
            await client.send_heartbeat()

    async def _read(self, client: SwannHttpClient) -> None:
        await client.login()
        data = await client._post_event_subscription()
        # Never use the library's fallback cursor numbers on this recorder.
        cursor = {key: data[key] for key in ("reader_id", "sequence", "lap_number")}
        self.states = alarm_states(data)
        self.channel_online, self.video_loss = channel_health(data)
        self.connected = True
        self._notify()
        while True:
            data, _ = await client._post("/API/Event/Check", data={
                **cursor,
                "ext_data": {"subscribe_type": [{"event": ["all"]}, {"aipushpic": ["all"]}]},
                "plus_eventchk": "eventAiPushPic",
                "subscribe_intelligence": True,
                "subscribe_record_sign": True,
            }, timeout=40)
            cursor.update({key: data[key] for key in cursor if key in data})
            changes = alarm_states(data)
            online, loss = channel_health(data)
            changed = any(target.get(key) != value
                          for target, values in ((self.states, changes),
                                                 (self.channel_online, online),
                                                 (self.video_loss, loss))
                          for key, value in values.items())
            self.states.update(changes)
            self.channel_online.update(online)
            self.video_loss.update(loss)
            if changed:
                self._notify()
            # Bound requests even if firmware responds immediately with no changes.
            await asyncio.sleep(0.2)

    async def run(self) -> None:
        delay = 2
        while True:
            client = self._factory()
            try:
                async with asyncio.TaskGroup() as group:
                    group.create_task(self._heartbeat(client))
                    group.create_task(self._read(client))
            except asyncio.CancelledError:
                raise
            except ExceptionGroup:
                # Recorder responses can contain private details; do not log them.
                _LOGGER.debug("Swann event connection interrupted; reconnecting")
            finally:
                had_connection = self.connected
                self.connected = False
                self.states.clear()
                self.channel_online.clear()
                self.video_loss.clear()
                self._notify()
                try:
                    async with asyncio.timeout(5):
                        await client.close()
                except (HttpApiError, OSError, TimeoutError):
                    _LOGGER.debug("Swann event session logout did not complete")
            delay = 2 if had_connection else min(delay * 2, 60)
            await asyncio.sleep(delay)
