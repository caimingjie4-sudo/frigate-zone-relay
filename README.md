# Zone Relay

[简体中文](README_zh.md) · [Reproduction and limits](docs/validation.md) · [Event rules](docs/engine.md) · [MIT](LICENSE)

Zone Relay turns Frigate person events into Home Assistant occupancy and entry signals, merging short tracking gaps locally when the boxes overlap.

![Synthetic example with one alert when B appears where A just disappeared](docs/replay-en.png)

## Try the replay

Open the single file `zone-relay-0.1.1-replay.html`, or generate it from source using Python 3.11 or newer and the standard library.

```sh
python -B src/replay.py --out build/replay
```

Open `build/replay/index.html`. Compare cases 1 and 8, then change the hold from 4 seconds to 0. Their packets are identical. One visitor changed track IDs in the first case. In the other, a different visitor appeared at the same spot. Disabling the hold catches the second arrival and adds an extra alert for the first visitor. Case 2 shows how to catch a new arrival even when occupancy stays on.

## Install in Home Assistant

Use Home Assistant Core 2026.12 or newer with its MQTT integration configured and Frigate publishing [person and zone events](https://docs.frigate.video/integrations/mqtt/) to the same broker. Keep both clocks synchronized. Manual installation was tested with Core 2026.12.0 and 2026.12.4. Other versions, physical cameras and online Marketplace installation remain unverified.

1. Back up the HA configuration. Extract `zone-relay-0.1.1.zip` and copy `custom_components/zone_relay` into the same location under the HA configuration directory. The same folder is available in the source tree. Check that `custom_components/zone_relay/manifest.json` is present relative to `configuration.yaml`.
2. Restart HA. Under **Settings → Devices & services → Add integration**, search for **Zone Relay**.
3. Enter a camera ID, zone ID and MQTT topic prefix. The examples use `demo_cam`, `entry` and `frigate`. Use exact, case-sensitive IDs from the Frigate configuration. Add an entry per zone. Each entry reuses the HA MQTT connection.
4. Check the device page. Setup, options changes and reconnects require fresh observations. To remove a zone, delete its HA config entry. After removing all entries, you can remove just `custom_components/zone_relay` and restart HA.

### Use the signals

- **Occupancy** is a binary sensor. `on` means an observed or briefly held track is in the zone. `off` means there are no active or held tracks in the zone. Long silence produces `unknown`, and an explicit disconnect produces `unavailable`. Neither indicates an empty zone.
- **Entry** records the most recent arrival. To observe individual alerts, listen for `zone_relay_entry` in HA Developer Tools. Filter `entity_id` by the actual `event.*` entity ID from the device page. Each event also contains `decision` and `tracks`. Leave the event entity enabled. The integration sends no phone notifications of its own.
- The sensor attributes `phase`, `decision` and `tracks` describe the current phase, latest meaningful decision and number of active or held tracks. Counts can differ from the number of people. `rejoined` indicates a continued track. `entered_no_box` indicates an alert with insufficient position evidence to merge.

### Tune the hold

In integration options, choose a hold time in seconds. The default is **4 seconds** after an in-zone track ends. A new ID can continue an ended track if the timing fits, their boxes have intersection over union of at least 0.5, and there is a single match with no active conflict. An observed exit and re-entry alerts again. Set the hold to **0** to disable merging across IDs.

Events older than **15 seconds** are discarded by default. After **180 seconds** without fresh evidence, occupancy becomes unknown. Frigate can be quiet even when a person is present. Zone Relay cannot identify people, track across cameras, detect falls or guarantee safety. Avoid relying on it alone for access control, medical or emergency decisions.

## What stays local

The integration subscribes only to `<prefix>/events`, `<prefix>/available` and `<prefix>/<camera>/status/detect`. The first carries events for all cameras under that prefix. The integration filters by camera and `person` after receipt. It keeps short-lived tracking state in memory. It never requests frames or snapshots, uploads data or requires another inference server.

HA stores the camera and zone configuration. Entity names can include these IDs, and HA history settings apply. Broker retention, debug logs and user-configured notifications have their own privacy settings. Inspect exports before sharing. Integration diagnostics include only state, health flags and counters.

## Verify

```sh
python -B -m unittest discover -s tests
```

At the default hold, the nine synthetic scenarios matched 12 of 13 scripted entries with one duplicate and one miss. These examples include counterexamples and cannot predict accuracy in real homes. See [the comparison, limitations and isolated integration test](docs/validation.md).
