"""Regression cases based on the NVR8-8580 responses observed on hardware."""

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import unquote, urlsplit

import pytest
from swann.exceptions import HttpApiError

FILE = Path(__file__).parents[1] / "custom_components/swann_local/api.py"
SPEC = importlib.util.spec_from_file_location("swann_local_api_test", FILE)
api = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = api
SPEC.loader.exec_module(api)

SYSTEM = {"device_name": "House", "device_type": "NVR8-8580",
          "hardware_version": "DM-357", "software_version": "V8.1.0-20220418",
          "mac_address": "BC-51-FE-00-00-01", "client": "9000,61711"}
CHANNELS = {"channel_max": 8, "channel_info": {
    f"CH{number}": {"alias": f"CH{number}", "state": "Online",
                    "mainstream": "3840x2160, 15Fps, 6Mbps",
                    "substream": "1280x720, 15Fps, 512Kbps"}
    for number in (1, 2, 7)
}}


def test_old_firmware_missing_ports_and_online_channels():
    recorder = api.parse_recorder(SYSTEM, CHANNELS, {}, "10.0.0.190")
    assert recorder.model == "NVR8-8580"
    assert recorder.identifier == "bc51fe000001"
    assert [channel.number for channel in recorder.channels] == [1, 2, 7]
    assert all(channel.online for channel in recorder.channels)
    assert recorder.channel_slots == 8


def test_offline_camera_keeps_channel_but_unused_slot_is_excluded():
    recorder = api.parse_recorder(SYSTEM, {"channel_info": {
        "CH2": {"state": "Offline"}, "CH1": {"state": "Disable"},
    }}, {}, "nvr.local")
    assert len(recorder.channels) == 1
    assert recorder.channels[0].number == 2
    assert recorder.channels[0].online is False


def test_stream_matches_existing_working_camera_and_escapes_credentials():
    channel = api.parse_recorder(SYSTEM, CHANNELS, {}, "10.0.0.190").channels[-1]
    for quality, path in [("main", "/ch07/0"), ("sub", "/ch07/1")]:
        url = urlsplit(api.stream_url("10.0.0.190", "a@b", "p:/?#@%", channel, quality, 554))
        assert url.hostname == "10.0.0.190"
        assert url.path == path
        assert unquote(url.username) == "a@b"
        assert unquote(url.password) == "p:/?#@%"
        assert url.query == ""


def test_reported_port_and_explicit_stream_url():
    data = {"channel_info": {"CH1": {"state": "Online", "mainstream_url": "rtsp://nvr.local:8554/custom"}}}
    recorder = api.parse_recorder(SYSTEM, data, {"port": [{"service": "Rtsp", "internal_port": 8554}]}, "nvr.local")
    assert recorder.rtsp_port == 8554
    url = api.stream_url("nvr.local", "admin", "secret", recorder.channels[0], "main", 554)
    assert urlsplit(url).port == 8554
    assert urlsplit(url).path == "/custom"


def test_recorder_cannot_redirect_credentials_to_another_host():
    channel = api.Channel(1, "Front", True, "", "", "rtsp://other.local/video")
    with pytest.raises(api.CannotConnect):
        api.stream_url("nvr.local", "admin", "secret", channel, "main", 554)


def test_authentication_rejection_and_logout():
    async def run():
        client = AsyncMock()
        client.login.side_effect = HttpApiError("HTTP Digest authentication was rejected")
        with patch.object(api, "SwannHttpClient", return_value=client):
            instance = api.SwannApi("nvr.local", 85, "admin", "wrong", object())
            with pytest.raises(api.InvalidAuth):
                await instance.fetch()
        client.close.assert_awaited_once()
        client._post.assert_not_called()
    asyncio.run(run())


def test_optional_network_endpoint_failure_does_not_hide_cameras():
    async def run():
        client = AsyncMock()
        client._post.side_effect = [(SYSTEM, {}), (CHANNELS, {}), HttpApiError("unsupported endpoint")]
        with patch.object(api, "SwannHttpClient", return_value=client):
            instance = api.SwannApi("nvr.local", 85, "admin", "secret", object())
            recorder = await instance.fetch()
        assert len(recorder.channels) == 3
        client.close.assert_awaited_once()
    asyncio.run(run())


def test_malformed_channels_fail_instead_of_removing_all_cameras():
    with pytest.raises(api.CannotConnect):
        api.parse_recorder(SYSTEM, {}, {}, "nvr.local")


def test_optional_status_failure_preserves_camera_discovery():
    async def run():
        client = AsyncMock()
        client._post.side_effect = [(SYSTEM, {}), (CHANNELS, {}), ({}, {})]
        for method in (client.fetch_disk_info, client.fetch_recording_status,
                       client.fetch_alarm_configurations):
            method.side_effect = HttpApiError("unsupported firmware feature")
        with patch.object(api, "SwannHttpClient", return_value=client):
            recorder = await api.SwannApi("nvr.local", 85, "admin", "secret", object()).fetch()
        assert len(recorder.channels) == 3
        assert recorder.disks is None
        assert recorder.recordings is None
        assert recorder.alarm_configurations is None
        client.close.assert_awaited_once()
    asyncio.run(run())


def test_full_disk_and_idle_recording_are_valid_states_and_alarm_queries_are_cached():
    async def run():
        client = AsyncMock()
        client._post.side_effect = [(SYSTEM, {}), (CHANNELS, {}), ({}, {})] * 2
        disk = api.DiskMetadata(1, 1, "Test disk", "private", "1", "Normal", "", "Full",
                                1907729, 0, 0, 0, False, False)
        client.fetch_disk_info.return_value = ((disk,), {"over_write": "Auto"})
        client.fetch_recording_status.return_value = (api.HttpRecordingStatus(1, False, "Enable"),)
        client.fetch_alarm_configurations.return_value = ()
        with patch.object(api, "SwannHttpClient", return_value=client):
            instance = api.SwannApi("nvr.local", 85, "admin", "secret", object())
            await instance.fetch()
            recorder = await instance.fetch()
        assert recorder.disks[0].status == "Full"
        assert recorder.disks[0].free_size == 0
        assert recorder.overwrite == "Auto"
        assert recorder.recordings[0].recording is False
        client.fetch_alarm_configurations.assert_awaited_once()
        assert client.fetch_recording_status.await_count == 2
    asyncio.run(run())


def test_detection_settings_preserve_false_and_zero_without_inventing_support():
    recorder = api.parse_recorder(SYSTEM, CHANNELS, {}, "nvr.local")
    reported = SimpleNamespace(channel=1, enabled=False, sensitivity=0,
                               detection_type=None, uses_ai_parameters=None,
                               unavailable_reason=None, rules=())
    missing = SimpleNamespace(channel=2, enabled=None, sensitivity=None,
                              detection_type=None, uses_ai_parameters=None,
                              unavailable_reason=None, rules=())
    recorder = api.replace(recorder, alarm_configurations=(
        SimpleNamespace(error=None, alarm_type="Motion", channels=(reported, missing)),))
    assert api.detection_settings(recorder, 1) == {"Motion": {"enabled": False, "sensitivity": 0}}
    assert api.detection_settings(recorder, 2) == {}
