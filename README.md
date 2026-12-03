<p align="center">
  <img src="custom_components/swann_local/brand/logo.png" alt="Swann" width="480">
</p>

# Swann Local for Home Assistant

Connect your Swann recorder to Home Assistant over your local network. Sign in once to add your cameras automatically—no per-camera YAML required.

- Live camera feeds and previews.
- Motion and person/vehicle detection events.
- Camera connectivity and recording status.
- Recorder storage and disk information.

Tested with the **Swann NVR8-8580**. Features depend on your recorder and cameras.

## Installation

### HACS / Marketplace

[![Add Swann Local](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=EionRobb&repository=swann-homeassistant&category=integration)

Use the button above, or add `https://github.com/EionRobb/swann-homeassistant` as a custom repository with type **Integration**. Install **Swann Local**, then restart Home Assistant.

### Manual

Copy this repository's `custom_components/swann_local` folder into your Home Assistant configuration's `custom_components` directory, then restart Home Assistant.

## Setup

1. Go to **Settings → Devices & services → Add integration → Swann Local**.
2. Enter your recorder's local address, web port (usually **85**), username and password. Use the recorder login, rather than your Swann cloud account.
3. Your cameras and sensors will appear automatically. AI detection sensors appear when the recorder reports an alarm.

Home Assistant must be able to reach the recorder on your local network. Select the main or sub stream from the integration's **Configure** menu.

*An independent community integration, not affiliated with Swann. Swann artwork is from [au.swann.com](https://au.swann.com/).*
