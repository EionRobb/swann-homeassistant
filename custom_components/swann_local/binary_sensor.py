"""Recorder-reported motion and intelligent alarm states."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                           async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    feed = coordinator.events
    known: set[tuple[int, str]] = set()

    @callback
    def discover() -> None:
        channels = {channel.number: channel for channel in coordinator.data.channels}
        keys = {(number, "motion") for number in channels} | set(feed.states)
        new = keys - known
        known.update(key for key in new if key[0] in channels)
        async_add_entities(SwannAlarm(coordinator, entry, channels[number], kind)
                           for number, kind in sorted(new) if number in channels)

    discover()
    entry.async_on_unload(feed.subscribe(discover))
    entry.async_on_unload(coordinator.async_add_listener(discover))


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
