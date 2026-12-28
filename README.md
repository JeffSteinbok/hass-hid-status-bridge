# HidStatusBridge for Home Assistant

[![Install on Home Assistant](https://img.shields.io/badge/Home%20Assistant-Install-03A9F4?style=flat&logo=homeassistant&logoColor=white)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=JeffSteinbok&repository=hass-hid-status-bridge&category=integration)
[![Latest stable release](https://img.shields.io/github/v/release/JeffSteinbok/hass-hid-status-bridge?style=flat&logo=github&label=Release)](https://github.com/JeffSteinbok/hass-hid-status-bridge/releases/latest)

[![CI](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/ci.yaml/badge.svg)](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/ci.yaml)
[![Release workflow](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/release.yaml/badge.svg)](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/release.yaml)
[![License: MIT](https://img.shields.io/github/license/JeffSteinbok/hass-hid-status-bridge)](LICENSE)

Monitor HID devices connected to a Windows PC from Home Assistant. One local request returns the devices, their capabilities and current readings. The integration is read-only. No per-device YAML, cloud account for polling or USB passthrough to Home Assistant is needed.

## Requirements

- **Home Assistant 2026.10.4 or later.** The [Marketplace](https://www.home-assistant.io/integrations/marketplace/) install path needs 2026.11 or later.
- **A Windows PC running [HidStatusBridge](https://github.com/JeffSteinbok/hid-status-bridge) v0.1.1 or later**, with your USB device connected. Install it first by following the bridge's [Install](https://github.com/JeffSteinbok/hid-status-bridge#install) steps. This integration needs `GET /v1/snapshot` ([snapshot v1](https://github.com/JeffSteinbok/hid-status-bridge/blob/main/docs/snapshot.md)), so a server that only provides `/status` cannot be used. The bridge is Windows only for now. The integration is read-only, and the bridge reads HID feature reports only.
- **Selected devices.** The bridge shares nothing until you add each device's `deviceId` to its `deviceIds` setting. Run `hidstatus choices` on the PC to list them. Verified devices are the CyberPower CP1500PFCLCDa and the Elgato Stream Deck MK.2.
- **A reachable address.** The bridge listens on `127.0.0.1:8765` by default. Home Assistant can reach that only if it runs on the same PC outside a container or VM. Otherwise set `server.bindAddress` in the bridge settings to the PC's private IP address, restart the bridge and allow only the Home Assistant host through the Windows firewall. The bridge doesn't change firewall rules. The listener has no authentication or TLS, so keep it off the public internet. A trusted HTTPS proxy can restrict access by source address. The integration accepts no credentials, path prefixes or redirects. Synchronize both clocks.
- **A quick check.** On the PC, `hidstatus version` prints the bridge version. From the Home Assistant host, `http://<bridge-address>:8765/v1/snapshot` must return HTTP 200 with `"schemaVersion": 1`. The response includes device IDs, so keep it private.

## Install

1. **Add the repository.** In HACS, open the menu, choose **Custom repositories**, paste `https://github.com/JeffSteinbok/hass-hid-status-bridge`, set the type to **Integration** and select **Add**. For Marketplace, sign in as an administrator and select the **Home Assistant Install** badge above, or go to **Settings → Marketplace**, review the community code warning, select **Add from link**, paste the same URL and connect GitHub if prompted. If prompted for **Type**, select **Integration**.
2. **Download it.** Open **HidStatusBridge**, select **Download** (HACS) or **Install** (Marketplace), review the version and confirm.
3. **Restart Home Assistant** when prompted. Marketplace may prompt under **Settings → System → Repairs**.
4. **Add the integration.** Go to **Settings → Devices & services → Add integration → HidStatusBridge**. Enter the bridge origin: scheme, host and port, with no path. For example `http://192.168.1.50:8765` (use the address of the Windows PC) or `http://127.0.0.1:8765` if Home Assistant runs on the same PC. Select **Submit**. Repeat for each distinct bridge.
5. **Check the result.** Open the integration entry to see devices. Rename devices and entities there. The entry menu's **Reconfigure** changes the address for the same bridge. A different bridge identity requires a separate entry.

## Upgrade

The two parts upgrade independently. Neither upgrade needs a settings change in the other.

**Integration**

1. In HACS, an update appears under **Settings → Updates** when a newer release exists. For Marketplace, keep GitHub connected. It checks repositories added by link every 48 hours.
2. Review the release notes, select **Update** and restart Home Assistant. Your bridge entry, devices and entity history are kept.
3. If you changed template metadata on the bridge, reload the entry from **Settings → Devices & services**.

**Bridge on the Windows PC.** Follow the bridge's [Upgrade](https://github.com/JeffSteinbok/hid-status-bridge#upgrade) steps. Keep the same Windows account and settings so the bridge ID and device IDs stay the same. If the bridge ID changes, Home Assistant rejects the address as belonging to another bridge until you confirm a new setup.

## What appears

HA generates entity IDs from the device and field names. Use the entity picker to find yours. These are example readings from a battery backup (UPS) and a device with display settings.

| Device | Entities | Meaning |
| --- | --- | --- |
| UPS | Battery 90%, Remaining runtime 900 s | Charge and estimated time left |
| UPS | AC power on, Charging on, Battery full off, Low battery off | Four independent binary sensors |
| UPS | Input voltage 120 V, Output voltage 121 V, Load 32% | Live measurements |
| UPS | Output power 320 W | Measured instantaneous load |
| UPS | Rated power 1000 W | Static diagnostic capacity |
| Display device | Key rows 3, Key columns 5, Key width 72 px, Key height 72 px | Diagnostic key geometry |
| Display device | LCD width 480 px, LCD height 272 px, Sleep timeout 86400 s | Diagnostic settings. Zero timeout means disabled and exposes `disabled: true`. No sleep state or input events. |

Home Assistant chooses icons for readings with a supported device class, so the battery icon can track charge level. Other fields can supply an optional `mdi:` icon or binary on/off icons. Missing or malformed hints fall back to built-in defaults for UPS load, battery full and display geometry. Icons you set in Home Assistant take priority.

New devices and fields appear on the next successful snapshot, even after an empty scan. There is no advertised network discovery service, so enter the bridge URL manually. Custom integer and boolean fields become sensors and binary sensors. Supported metadata supplies names, units, classes and icons. Missing or unrecognized hints fall back to generic presentation. Reload the entry after changing existing template metadata. Each request has a 10-second timeout. Snapshots larger than 1 MiB, 128 devices or 1,024 fields are rejected to bound resource use.

## Estimate UPS energy

1. Open **Settings → Devices & services → Helpers → Create helper → Integral**. Select **Output power** in W as the input. **Rated power** is the nameplate limit and cannot measure consumption.
2. Name it **UPS output energy**, choose metric prefix **k** and time unit **h**. Left sum suits a load that changes in steps. Set a maximum sub-interval such as 5 minutes to refresh during steady readings. Confirm the result is in **kWh**.
3. Under the Energy dashboard configuration, add that helper once as **Individual devices** consumption. Do not also add an old integral or add the same load as a grid source. If downstream devices are metered, avoid counting both their total and the UPS output as independent loads.

This is an [estimate from sampled power](https://www.home-assistant.io/integrations/integration/). Gaps and brief changes affect accuracy. It excludes conversion losses and battery charging upstream.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Cannot connect or unsupported endpoint | Check the listener, port, DNS, firewall, proxy certificate and snapshot build from HA's network. A container's loopback points to itself. |
| Connected but no devices | The bridge shares only devices listed in its `deviceIds` setting. Compare it with `hidstatus choices`, then restart the bridge. Check `hidstatus list` and validate templates. Missing or duplicate serials can prevent stable assignment. The bridge may permanently flag a collision. Never assign by USB order. |
| Unavailable reading | Missing fields, failed reports, unplugging, ambiguity, stale samples and failed polls all cause unavailability. Reconnect and wait for a valid scan. Valid zero and false readings are preserved. |
| Busy or delayed | Stop redundant clients. Polls wait at least 30 seconds and honor longer intervals. HTTP 429 adds jitter to the retry delay. Timeouts and server errors back off. Samples expire normally 90 seconds after scan start. |
| Clock skew | Freshness never compares the bridge clock with Home Assistant's. The integration uses the bridge's own time-to-live (`expiresAt - sampledAt`, less the age at delivery from the response `Date` header when present), counted from when HA received the sample. A bridge or HA clock that is minutes off is harmless. A bridge whose `sampledAt` stops advancing, or that reports `stale: true`, still goes unavailable after the time-to-live. |
| Address belongs to another bridge | Check the serving account and identity storage before adding a replacement. Duplicate bridge IDs are rejected even through a different address. |

Report issues with synthetic examples only. Omit URLs, network addresses, identifiers, serials, paths, raw snapshots and logs. See [testing and release notes](RELEASE.md) for contributor instructions.

## License

[MIT License](LICENSE) © 2026 Jeff Steinbok.
