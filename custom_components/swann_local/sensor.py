"""Recorder-wide diagnostic sensors attached to the parent recorder device."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

COUNTS = {"online": "Online cameras", "configured": "Configured cameras",
          "recording": "Recording cameras", "disks": "Disk count",
          "overwrite": "Overwrite mode"}
DISK_VALUES = {"status": "Status", "capacity": "Capacity",
               "free": "Free space", "usage": "Used space"}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                           async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    async_add_entities(RecorderSensor(coordinator, entry, key) for key in COUNTS)
    known = set()

    @callback
    def discover() -> None:
        new = {disk.id for disk in coordinator.data.disks or ()} - known
        known.update(new)
        async_add_entities(RecorderSensor(coordinator, entry, key, disk_id)
                           for disk_id in sorted(new) for key in DISK_VALUES)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class RecorderSensor(CoordinatorEntity, SensorEntity):
    """Read-only recorder counters and per-disk diagnostics."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, key, disk_id=None):
        super().__init__(coordinator)
        self.key, self.disk_id = key, disk_id
        identifier = entry.unique_id or coordinator.data.identifier
        self._attr_unique_id = f"{identifier}_{key}" if disk_id is None else f"{identifier}_disk_{disk_id}_{key}"
        self._attr_name = COUNTS[key] if disk_id is None else f"Disk {disk_id} {DISK_VALUES[key].lower()}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, identifier)})
        self._attr_icon = "mdi:harddisk" if disk_id is not None else "mdi:video-box"
        if key in {"capacity", "free"}:
            self._attr_device_class = SensorDeviceClass.DATA_SIZE
            self._attr_native_unit_of_measurement = "MiB"
        elif key == "usage":
            self._attr_native_unit_of_measurement = "%"
        if key not in {"status", "overwrite"}:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def disk(self):
        return next((d for d in self.coordinator.data.disks or () if d.id == self.disk_id), None)

    @property
    def available(self):
        data = self.coordinator.data
        supported = (self.disk is not None if self.disk_id is not None else
                     data.recordings is not None if self.key == "recording" else
                     data.disks is not None if self.key == "disks" else
                     data.overwrite is not None if self.key == "overwrite" else True)
        return super().available and supported

    @property
    def native_value(self):
        data = self.coordinator.data
        if self.disk_id is None:
            return {"online": sum(c.online for c in data.channels),
                    "configured": len(data.channels),
                    "recording": sum(r.recording for r in data.recordings or ()),
                    "disks": len(data.disks or ()), "overwrite": data.overwrite}[self.key]
        disk = self.disk
        if disk is None:
            return None
        return {"status": disk.status, "capacity": disk.total_size,
                "free": disk.free_size,
                "usage": round(100 * (1-disk.free_size/disk.total_size), 1)
                if disk.total_size > 0 else None}[self.key]

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if self.disk_id is not None:
            disk = self.disk
            return {"model": disk.model, "firmware": disk.firmware,
                    "type": disk.device_type} if disk else {}
        if self.key in {"online", "configured"}:
            return {"channel_slots": data.channel_slots,
                    "online_channels": [c.number for c in data.channels if c.online],
                    "offline_channels": [c.number for c in data.channels if not c.online]}
        if self.key == "recording":
            return {"recording_channels": [r.channel for r in data.recordings or () if r.recording]}
        return {}
