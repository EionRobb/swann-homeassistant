# Swann Local for Home Assistant

An initial custom integration for Swann/RaySharp recorders. Configure the recorder address, web port and local credentials once under Settings → Devices & services → Add integration → Swann Local. It creates a recorder device and a camera device/entity for each connected channel. No camera YAML is required.

Install `custom_components/swann_local` into Home Assistant's `custom_components` directory and restart Home Assistant. For the tested NVR8-8580 the web port is 85. The recorder credentials are device credentials, rather than a Swann cloud account.

The native local web API discovers cameras and reads recorder information through pyswann 0.0.29. An adapter handles older NVR firmware that reports channel states as `Online` and omits fields required by pyswann's typed metadata parser. Metadata sessions are released after each refresh. Metadata refreshes every five minutes and newly connected channels are added automatically. Offline channels retain stable entity IDs.

Version 0.2 adds motion binary sensors using a separate persistent HTTP event subscription (`/API/Event/Check`), following pyswann's subscription and cursor protocol. Initial false states are retained, explicit on/off reports update the sensors, and missing fields never clear an alarm. A heartbeat keeps the session alive; connection failures make sensors unavailable and reconnect with backoff. On reconnection states are unknown until reported again. Intelligent alarm sensors are discovered only when their subtype is actually reported. The `pd` (observed on this recorder) and `pd_vd` subtypes are labelled “Person or vehicle,” following pyswann's combined classification. Named face recognition is not implemented.

Video uses the recorder's existing RTSP channel streams (`/ch01/0`, `/ch02/0`, etc.). Explicit stream URLs are used if returned by the recorder. The main stream is the default; Options can select the sub stream or override the RTSP port for the entire recorder. Home Assistant's stream integration generates video previews and still images.

Reconfigure updates the recorder address or login. Authentication failures initiate Home Assistant's reauthentication flow. Credentials stay in Home Assistant's config entry and are never included in entity attributes or diagnostics.

This version covers local login, automatic camera discovery, recorder information, stream selection, camera video and recorder alarm states. Recording-library browsing and native video demultiplexing are not implemented. Existing manually configured camera entities are left in place so dashboard migration can be checked before removing them.

Development checks: `python -m pytest tests` and `ruff check custom_components tests`. Integration behavior must also be validated on the target Home Assistant runtime.
