# HidStatusBridge for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://my.home-assistant.io/redirect/hacs_repository/?owner=JeffSteinbok&repository=hass-hid-status-bridge&category=integration)

[![CI](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/ci.yaml/badge.svg)](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/ci.yaml)
[![Release workflow](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/release.yaml/badge.svg)](https://github.com/JeffSteinbok/hass-hid-status-bridge/actions/workflows/release.yaml)
[![Latest release](https://img.shields.io/github/v/release/JeffSteinbok/hass-hid-status-bridge)](https://github.com/JeffSteinbok/hass-hid-status-bridge/releases)
[![License: MIT](https://img.shields.io/github/license/JeffSteinbok/hass-hid-status-bridge)](LICENSE)

Monitor HID devices connected to a Windows PC from Home Assistant. One local request returns the devices, their capabilities and current readings. The integration is read-only. No per-device YAML, cloud account for polling or USB passthrough to Home Assistant is needed.

> **Before installing** · Marketplace needs this integration on the repository's default branch or in a published version. A pull request alone is insufficient. The bridge also needs the snapshot API described below. A server that only provides `/status` cannot be used.

## Prepare the bridge

- Use Home Assistant **2026.11 or later** for [Marketplace](https://www.home-assistant.io/integrations/marketplace/). The integration's Core minimum is 2026.10.4.
- Use a Windows build of [HidStatusBridge](https://github.com/JeffSteinbok/hid-status-bridge) with [snapshot v1](https://github.com/JeffSteinbok/hid-status-bridge/blob/9386a15d3208d12c4225f5602d80c86da91b08af/docs/snapshot.md). At initial development [PR 6](https://github.com/JeffSteinbok/hid-status-bridge/pull/6) was open at `9386a15`, with no published bridge release to recommend. Check `hidstatus version` and confirm that `GET /v1/snapshot` returns HTTP 200 and `schemaVersion` 1. Keep the result private. To build that revision, follow the bridge README and run `dotnet publish src/CLI -c Release -o artifacts/app` in the bridge checkout.
- Each device model needs a matching, trusted bridge template with stable field keys and unique device serials. Use a bridge build that includes the template for your device, or add the template JSON to the snapshot build's templates directory.
- Run `hidstatus validate`, then `hidstatus serve` under a consistent Windows account. Restart the server after template edits. Keep the account's identity directory private and persistent. Losing it changes identifiers. Never copy it between active installations.
- The server defaults to loopback on port 8765. For a separate HA host, bind to the appropriate private interface and restrict firewall access to HA. The native listener has no authentication or TLS. Keep it off the public internet. A trusted HTTPS proxy can restrict access by source address. The integration accepts no credentials, path prefixes or redirects. Synchronize both clocks.

## Install and configure

1. Sign in as an administrator. Go to **Settings → Marketplace**, review the community code warning and select **Add from link** in the upper right. Connect GitHub when prompted.
2. Under **GitHub link**, paste `https://github.com/JeffSteinbok/hass-hid-status-bridge` and select **Add**. If prompted for **Type**, select **Integration** and **Add** again.
3. Open **HidStatusBridge**, select **Install**, review the version and confirm **Install**. Restart if prompted under **Settings → System → Repairs**.
4. Continue in the setup dialog or go to **Settings → Devices & services → Add integration → HidStatusBridge**. Enter the bridge origin, for example `http://bridge.example:8765`, substituting the address reachable from HA. Select **Submit**. Repeat for each distinct bridge.
5. Open the integration entry to see devices. Rename devices and entities there. The entry menu's **Reconfigure** changes the address for the same bridge. A different bridge identity requires a separate entry.

**Updates** · Keep GitHub connected. Marketplace checks repositories added by link every 48 hours. Open **Settings → Updates**, review the integration release notes, install the update and restart Home Assistant. Update the Windows bridge separately.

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
| Connected but no devices | Check `hidstatus list` and validate templates. Missing or duplicate serials can prevent stable assignment. The bridge may permanently flag a collision. Never assign by USB order. |
| Unavailable reading | Missing fields, failed reports, unplugging, ambiguity, stale samples and failed polls all cause unavailability. Reconnect and wait for a valid scan. Valid zero and false readings are preserved. |
| Busy or delayed | Stop redundant clients. Polls wait at least 30 seconds and honor longer intervals. HTTP 429 adds jitter to the retry delay. Timeouts and server errors back off. Samples expire at the server deadline, normally 90 seconds after scan start. |
| Address belongs to another bridge | Check the serving account and identity storage before adding a replacement. Duplicate bridge IDs are rejected even through a different address. |

Report issues with synthetic examples only. Omit URLs, network addresses, identifiers, serials, paths, raw snapshots and logs. See [testing and release notes](RELEASE.md) for contributor instructions.

## License

[MIT License](LICENSE) © 2026 Jeff Steinbok.
