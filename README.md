<p align="center">
  <img src="custom_components/swann_local/brand/logo.png" alt="Swann" width="480">
</p>

# Swann Local for Home Assistant

An initial custom integration for Swann/RaySharp recorders. Configure the recorder address, web port and local credentials once under Settings → Devices & services → Add integration → Swann Local. It creates a recorder device and a camera device/entity for each connected channel. No camera YAML is required.

## Installation

### Install using HACS

The HACS link below is prepared for publication at `EionRobb/swann-homeassistant`.
Until that GitHub repository is published, use the manual installation steps.

[![Open Swann Local in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=EionRobb&repository=swann-homeassistant&category=integration)

Once published, add `https://github.com/EionRobb/swann-homeassistant` under
**HACS → Custom repositories**, with the category **Integration**.

1. Click the badge above or open **Swann Local** in HACS.
2. Select **Download**, choose the version, and confirm the download.
3. Restart Home Assistant.

HACS must already be installed. See the [HACS documentation](https://www.hacs.xyz/docs/use/)
for installation and availability on your Home Assistant version.

### Install manually

1. Download this repository and extract the archive, or use a local checkout.
2. Open your Home Assistant configuration directory—the folder containing `configuration.yaml`.
3. Create a `custom_components` directory there if it does not already exist.
4. Copy the entire `custom_components/swann_local` folder from this repository into it, including the translation files. The final path should be `custom_components/swann_local/manifest.json`.
5. Restart Home Assistant. If the integration does not appear when adding it, refresh the browser and clear its cache.

To update manually, replace the installed `swann_local` folder with the new version and restart Home Assistant. Your existing integration configuration is stored separately by Home Assistant.

### Set up the recorder

1. Go to **Settings → Devices & services → Add integration → Swann Local**.
2. Enter the recorder's local IP address or hostname, web port, username and password. For the tested NVR8-8580, the web port is **85**; use the port configured on your recorder if it differs.
3. Use the recorder's local device credentials, such as the `admin` account used in the Swann desktop app.
4. Submit the form. Swann Local creates the recorder device, connected cameras and motion sensors automatically. AI alarm sensors appear when their alarm type is reported.

Home Assistant must be able to reach the recorder on the local network. Stream options are available from the integration's **Configure** menu. No per-camera YAML is needed.

## How it works

The native local web API discovers cameras and reads recorder information through pyswann 0.0.29. An adapter handles older NVR firmware that reports channel states as `Online` and omits fields required by pyswann's typed metadata parser. Metadata sessions are released after each refresh. Metadata and recording status refresh every minute; detection settings refresh every five minutes. Newly connected channels are added automatically. Offline channels retain stable entity IDs.

Version 0.2 adds motion binary sensors using a separate persistent HTTP event subscription (`/API/Event/Check`), following pyswann's subscription and cursor protocol. Initial false states are retained, explicit on/off reports update the sensors, and missing fields never clear an alarm. A heartbeat keeps the session alive; connection failures make sensors unavailable and reconnect with backoff. On reconnection states are unknown until reported again. Intelligent alarm sensors are discovered only when their subtype is actually reported. The `pd` (observed on this recorder) and `pd_vd` subtypes are labelled “Person or vehicle,” following pyswann's combined classification. Named face recognition is not implemented.

Video uses the recorder's existing RTSP channel streams (`/ch01/0`, `/ch02/0`, etc.). Explicit stream URLs are used if returned by the recorder. The main stream is the default; Options can select the sub stream or override the RTSP port for the entire recorder. Home Assistant's stream integration generates video previews and still images.

Reconfigure updates the recorder address or login. Authentication failures initiate Home Assistant's reauthentication flow. Credentials stay in Home Assistant's config entry and are never included in entity attributes or diagnostics.

This version covers local login, automatic camera discovery, recorder information, stream selection, camera video and recorder alarm states. Recording-library browsing and native video demultiplexing are not implemented. Existing manually configured camera entities are left in place so dashboard migration can be checked before removing them.

## Recorder diagnostics

Version 0.3 adds read-only diagnostics on the parent recorder device: configured/online/recording camera counts, disk count, overwrite mode, recorder connectivity and event connectivity. Each disk exposes its reported status, capacity, free space and percentage used, with model/firmware attributes. A `Full` disk remains an ordinary status, including when automatic overwrite is enabled; it does not create a disk-fault alarm. The tested firmware reports disk capacity in MiB.

Each camera also has recording, connection and video-loss binary sensors. Connection and video loss use explicit event reports when available; recording activity is polled every minute. Recording attributes expose enabled status and current stream details when returned. Camera attributes include detection sensitivity, enablement and rules that the firmware actually reports. The parent recorder connection entity also includes a per-channel detection overview and local service ports. Missing optional endpoints leave the related diagnostic state unknown or unavailable without disabling camera streams. These features do not change recorder settings.

## Development

Development checks: `python -m pytest tests` and `ruff check custom_components tests`. Integration behavior must also be validated on the target Home Assistant runtime.

## Artwork

The Swann wordmark and emblem come from the [official Swann Australia website](https://au.swann.com/). The source wordmark is retained in `assets/swann-logo-white.png`; the blue emblem is extracted from that artwork for the square icon. PNG versions in `custom_components/swann_local/brand/` provide integration branding in Home Assistant 2026.3 and newer, including dark-theme and high-resolution variants. Copy this folder along with the integration when installing manually. The PNGs can be rebuilt with Pillow using `python tools/render_brand.py`.

Swann's logo and trademarks belong to their respective owners. This community integration is not affiliated with or endorsed by Swann.
