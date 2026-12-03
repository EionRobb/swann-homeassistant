"""Recorder-reported motion and intelligent alarm states."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import detection_settings
from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                           async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    feed = coordinator.events
    known: set[tuple[int, str]] = set()
    status_channels: set[int] = set()
    async_add_entities([SwannStatus(coordinator, entry, "recorder"),
                        SwannStatus(coordinator, entry, "events")])

    @callback
    def discover() -> None:
        channels = {channel.number: channel for channel in coordinator.data.channels}
        new_channels = set(channels) - status_channels
        status_channels.update(new_channels)
        async_add_entities(SwannStatus(coordinator, entry, kind, number)
                           for number in sorted(new_channels)
                           for kind in ("connected", "recording", "video_loss"))
        keys = {(number, "motion") for number in channels} | set(feed.states)
        new = keys - known
        known.update(key for key in new if key[0] in channels)
        async_add_entities(SwannAlarm(coordinator, entry, channels[number], kind)
                           for number, kind in sorted(new) if number in channels)

    discover()
    entry.async_on_unload(feed.subscribe(discover))
    entry.async_on_unload(coordinator.async_add_listener(discover))


class SwannStatus(CoordinatorEntity, BinarySensorEntity):
    """Recorder and channel connectivity or polled recording status."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, kind, number=None):
        super().__init__(coordinator)
        self.kind, self.number = kind, number
        identifier = entry.unique_id or coordinator.data.identifier
        device = identifier if number is None else f"{identifier}_channel_{number}"
        self._attr_unique_id = f"{device}_{kind}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device)})
        self._attr_name = {"recorder": "Recorder connection", "events": "Event connection",
                           "connected": "Connection", "recording": "Recording",
                           "video_loss": "Video loss"}[kind]
        if kind == "video_loss":
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        elif kind != "recording":
            self._attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        else:
            self._attr_icon = "mdi:record-rec"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.kind in {"events", "connected", "video_loss"}:
            self.async_on_remove(self.coordinator.events.subscribe(self.async_write_ha_state))

    @property
    def available(self):
        if self.number is None:
            return True
        if self.kind == "video_loss":
            return self.coordinator.events.connected
        return super().available

    @property
    def is_on(self):
        data = self.coordinator.data
        if self.kind == "recorder":
            return self.coordinator.last_update_success
        if self.kind == "events":
            return self.coordinator.events.connected
        if self.kind == "video_loss":
            return self.coordinator.events.video_loss.get(self.number)
        if self.kind == "connected":
            if self.coordinator.events.connected and self.number in self.coordinator.events.channel_online:
                return self.coordinator.events.channel_online[self.number]
            channel = next((c for c in data.channels if c.number == self.number), None)
            return channel.online if channel else None
        status = next((r for r in data.recordings or () if r.channel == self.number), None)
        return status.recording if status else None

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if self.kind == "recorder":
            return {"host": self.coordinator.api.host, "web_port": self.coordinator.api.port,
                    "services": dict(data.services), "channel_slots": data.channel_slots,
                    "detection_settings": {str(c.number): detection_settings(data, c.number)
                                           for c in data.channels}}
        if self.number is None:
            return {}
        result = {"channel": self.number}
        if self.kind == "recording":
            status = next((r for r in data.recordings or () if r.channel == self.number), None)
            if status:
                result.update({"recording_enabled": status.record_switch,
                               "stream_type": status.stream_type, "resolution": status.resolution,
                               "frame_rate": status.fps, "bitrate": status.bitrate})
        return result


class SwannAlarm(BinarySensorEntity):
    """An explicit recorder alarm, unknown until a state is received."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator, entry, channel, kind: str) -> None:
        self.coordinator = coordinator
        self.feed = coordinator.events
        self._key = (channel.number, kind)
        recorder_id = entry.unique_id or coordinator.data.identifier
        device_id = f"{recorder_id}_channel_{channel.number}"
        self._attr_unique_id = f"{device_id}_{kind}"
        self._attr_name = {"motion": "Motion", "pd_vd": "Person or vehicle",
                           "pd": "Person or vehicle"}.get(
            kind, f"Alarm {kind}")
        if kind == "motion":
            self._attr_device_class = BinarySensorDeviceClass.MOTION
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_id)})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.feed.subscribe(self.async_write_ha_state))
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return (self.feed.connected and self.coordinator.last_update_success
                and any(channel.number == self._key[0] and channel.online
                        for channel in self.coordinator.data.channels))

    @property
    def is_on(self) -> bool | None:
        return self.feed.states.get(self._key)

    @property
    def extra_state_attributes(self) -> dict:
        return {"channel": self._key[0], "alarm_type": self._key[1]}
