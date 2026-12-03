"""Read-only metadata adapter for Swann/RaySharp firmware variants.

pyswann 0.0.29 handles Digest login, cookies and CSRF. Its typed metadata
parser expects fields absent on NVR8-8580 firmware and misreads Online as
disabled. Keep the version-pinned raw transport dependency isolated here.
"""

import asyncio
import re
from dataclasses import dataclass, replace
from time import monotonic
from urllib.parse import quote, urlsplit, urlunsplit

from aiohttp import ClientSession
from swann.exceptions import HttpApiError
from swann.http import (
    DiskMetadata,
    HttpRecordingStatus,
    IntelligentAlarmConfiguration,
    SwannHttpClient,
)


class InvalidAuth(Exception):
    """The recorder rejected the credentials."""


class CannotConnect(Exception):
    """Recorder metadata could not be read."""


@dataclass(frozen=True)
class Channel:
    number: int
    name: str
    online: bool
    main_description: str
    sub_description: str
    main_url: str | None = None
    sub_url: str | None = None


@dataclass(frozen=True)
class Recorder:
    identifier: str
    name: str
    model: str
    firmware: str
    hardware: str
    channel_slots: int
    channels: tuple[Channel, ...]
    rtsp_port: int
    disks: tuple[DiskMetadata, ...] | None = None
    recordings: tuple[HttpRecordingStatus, ...] | None = None
    alarm_configurations: tuple[IntelligentAlarmConfiguration, ...] | None = None
    overwrite: str | None = None
    services: tuple[tuple[str, int], ...] = ()


def detection_settings(recorder: Recorder, number: int) -> dict:
    """Only expose settings actually reported, never infer unsupported alarms."""
    result = {}
    for configuration in recorder.alarm_configurations or ():
        if configuration.error:
            continue
        for channel in configuration.channels:
            if channel.channel != number:
                continue
            settings = {key: value for key, value in {
                "enabled": channel.enabled, "sensitivity": channel.sensitivity,
                "detection_type": channel.detection_type,
                "uses_ai_parameters": channel.uses_ai_parameters,
                "unavailable_reason": channel.unavailable_reason,
            }.items() if value is not None}
            if channel.rules:
                settings["rules"] = [{"number": rule.number, "enabled": rule.enabled,
                                      "type": rule.rule_type,
                                      "points": [{"x": p.x, "y": p.y} for p in rule.points]}
                                     for rule in channel.rules]
            if settings:
                result[str(configuration.alarm_type)] = settings
    return result


def parse_recorder(system: dict, channels: dict, network: dict, host: str) -> Recorder:
    """Normalize the metadata actually returned by older NVRs."""
    raw_channels = channels.get("channel_info")
    if not isinstance(raw_channels, dict):
        raise CannotConnect("Missing channel metadata")
    parsed = []
    for key, value in raw_channels.items():
        match = re.fullmatch(r"CH(\d+)", str(key))
        if not match or not isinstance(value, dict):
            raise CannotConnect("Invalid channel metadata")
        number = int(match[1])
        if number < 1:
            raise CannotConnect("Invalid channel number")
        state = str(value.get("state", "")).casefold()
        # Only omit slots explicitly reported as unused. Keep an offline
        # camera's entity so IDs and dashboard references survive an outage.
        if state in {"disable", "disabled", "unused", "empty", "nonsupport"}:
            continue
        parsed.append(Channel(
            number=number,
            name=str(value.get("alias") or f"Camera {number}"),
            online=state in {"online", "enable", "enabled", "connected"},
            main_description=str(value.get("mainstream", "")),
            sub_description=str(value.get("substream", "")),
            main_url=value.get("mainstream_url"),
            sub_url=value.get("substream_url"),
        ))
    mac = str(system.get("mac_address") or "").strip().lower()
    serial = str(system.get("serial_number") or "").strip()
    identifier = re.sub(r"[^a-f0-9]", "", mac) if mac else serial
    # Host fallback supports firmware that publishes neither identifier.
    # Reconfigure retains the existing entry ID if the host later changes.
    identifier = identifier or host.casefold()
    port = 554
    for item in network.get("port", []):
        if isinstance(item, dict) and str(item.get("service", "")).casefold() == "rtsp":
            try:
                candidate = int(item["internal_port"])
                if 1 <= candidate <= 65535:
                    port = candidate
            except (KeyError, TypeError, ValueError):
                pass
    return Recorder(
        identifier=identifier,
        name=str(system.get("device_name") or "Swann recorder"),
        model=str(system.get("device_type") or "Swann recorder"),
        firmware=str(system.get("software_version") or ""),
        hardware=str(system.get("hardware_version") or ""),
        channel_slots=int(channels.get("channel_max", len(parsed))),
        channels=tuple(sorted(parsed, key=lambda channel: channel.number)),
        rtsp_port=port,
        services=tuple((str(item["service"]), item["internal_port"])
                       for item in network.get("port", [])
                       if isinstance(item, dict) and isinstance(item.get("service"), str)
                       and type(item.get("internal_port")) is int
                       and 1 <= item["internal_port"] <= 65535),
    )


def stream_url(host: str, username: str, password: str, channel: Channel,
               stream: str, port: int) -> str:
    """Use an explicit recorder URL, otherwise its proven NVR channel path."""
    explicit = channel.sub_url if stream == "sub" else channel.main_url
    index = 1 if stream == "sub" else 0
    if explicit:
        parsed = urlsplit(explicit)
        if parsed.scheme in {"rtsp", "rtmp"} and parsed.hostname == host:
            # Use the configured local address and credentials, rather than
            # allowing metadata to redirect recorder credentials elsewhere.
            port = parsed.port or port
            path, query = parsed.path, parsed.query
            scheme = parsed.scheme
        else:
            raise CannotConnect("Recorder supplied an invalid stream URL")
    else:
        path, query, scheme = f"/ch{channel.number:02d}/{index}", "", "rtsp"
    address = f"[{host}]" if ":" in host else host
    auth = f"{quote(username, safe='')}:{quote(password, safe='')}@"
    return urlunsplit((scheme, f"{auth}{address}:{port}", path, query, ""))


class SwannApi:
    """Short-lived metadata sessions; event subscriptions are not started."""

    def __init__(self, host: str, port: int, username: str, password: str,
                 session: ClientSession) -> None:
        self.host = host
        self.port = port
        self._client = SwannHttpClient(host, port, username=username,
                                       password=password, websession=session)
        self._lock = asyncio.Lock()
        self._alarms = None
        self._alarm_checked = float("-inf")

    async def _optional(self, operation):
        """Optional firmware features must never make working cameras unavailable."""
        try:
            async with asyncio.timeout(8):
                return await operation()
        except (HttpApiError, OSError, TimeoutError, TypeError, ValueError, KeyError):
            return None

    async def fetch(self) -> Recorder:
        """Authenticate and read channels, then release the recorder session."""
        async with self._lock:
            try:
                async with asyncio.timeout(40):
                    try:
                        await self._client.login()
                    except HttpApiError as error:
                        if "authentication was rejected" in str(error).casefold():
                            raise InvalidAuth from error
                        raise
                    system, _ = await self._client._post("/API/SystemInfo/Base/Get")
                    channels, _ = await self._client._post("/API/SystemInfo/Channel/Get")
                    try:
                        network, _ = await self._client._post("/API/NetworkConfig/NetBase/Get")
                    except HttpApiError:
                        network = {}
                    recorder = parse_recorder(system, channels, network, self.host)
                    disk_result = await self._optional(self._client.fetch_disk_info)
                    recordings = await self._optional(self._client.fetch_recording_status)
                    if monotonic() - self._alarm_checked >= 300:
                        self._alarms = await self._optional(self._client.fetch_alarm_configurations)
                        self._alarm_checked = monotonic()
                    return replace(recorder,
                                   disks=disk_result[0] if disk_result is not None else None,
                                   overwrite=str(disk_result[1]["over_write"])
                                   if disk_result and disk_result[1].get("over_write") is not None else None,
                                   recordings=recordings, alarm_configurations=self._alarms)
            except InvalidAuth:
                raise
            except (HttpApiError, OSError, TimeoutError, TypeError, ValueError, KeyError) as error:
                raise CannotConnect from error
            finally:
                await self._client.close()
