# Reproduce the comparison

[中文](validation_zh.md) · [Setup](../README.md) · [Event rules](engine.md)

## Inspect the input

Run from the repository root with Python 3.11 or later.

```sh
python -B -m unittest discover -s tests
python -B src/replay.py --out build/replay
```

Open `build/replay/index.html` offline. The results also appear in `report.json` and `events.csv`. The HTML lets you switch languages, select a hold of 0, 2, 4 or 8 seconds and inspect each synthetic input. Left and right move a step. Playback compresses time. The labels are seconds since the scenario started.

[The scenario definitions](../examples/scenarios.json) use `t` for receipt time, `source` for an optional earlier timestamp and `x` for the left edge of a synthetic box. An `exit` expands to an update with empty `current_zones`. The first person packet is shown in [entry.json](../examples/entry.json). The replay uses a fixed historic clock. Do not publish these packets to a live broker.

The object payloads follow the fields used from the [Frigate MQTT contract](https://docs.frigate.video/integrations/mqtt/). Each scenario has its own engine. Only the synthetic packet, its retained flag and receipt time reach the production engine. `truth`, the visit key and gap annotations are used to score outputs. They never enter the decision function.

## Comparison at the default four seconds

| Rule | Matched / 13 | Extra | Missed | Unmatched |
|---|---:|---:|---:|---:|
| One alert per track ID | 12 | 2 | 1 | 0 |
| One per qualifying review ID | 9 | 0 | 4 | 0 |
| 120 seconds of camera quiet | 9 | 0 | 4 | 0 |
| Zone Relay | 12 | 1 | 1 | 0 |

The seven functional scenarios have 10 entries. Zone Relay matched all 10 with no duplicates. Two counterexamples add three entries, one miss and one duplicate. All four marked gaps in observation avoided a false `clear`. The default hold avoided one duplicate across the nine scenarios compared with one alert per ID. Both policies missed one visit, in different cases.

- The track and quiet controls start from the same eligible crossings as Zone Relay with merging disabled. The first records each distinct ID once. The second alerts on the first eligible crossing and restarts a 120-second timer after each one. This isolates the camera grouping idea in the [sam2kb blueprint](https://github.com/sam2kb/frigate-ai-notification-blueprint).
- The [Frigate notification guide](https://docs.frigate.video/guides/ha_notifications/) recommends the reviews feed. The review control alerts once per synthetic review containing an alert for a person and the selected zone. Related detections deliberately share a review in these examples. The review grouping was scripted. We did not run a Frigate detector or third-party blueprint.
- For each labeled visit, the first matched alert counts once. Further alerts for that visit count as extras, visits without an alert as misses, and alerts without a matching visit as unmatched. Only Zone Relay has an occupancy state here. A false clear means a marked gap sample showed `clear`.
- Entry times precede first packet receipt by **200 ms** in the script. All matched visits had a 200 ms median and maximum delay in this simulation. The time excludes video processing, HA scheduling and phone delivery.

Cases 1 and 8 deliberately have identical packets but different truth. One failure is unavoidable for a rule that sees only these observations. Case 9 omits a box. The check preserves a second alert. Performance depends on zone placement, camera motion, clock alignment and the upstream tracker. No real-world accuracy or safety claims follow from this suite.

## Isolated integration test

Use a disposable Linux environment with Python 3.14 and a Mosquitto 2 executable on `PATH`. Use a fresh virtual environment, away from a running Home Assistant installation. Installing dependencies requires network access. The test uses a temporary configuration, a real Core loader with a reduced bootstrap set and a short-lived local broker. It rejects external socket connections. It sends only synthetic events.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install homeassistant==2026.12.4 paho-mqtt==2.1.0 aiohasupervisor==0.11.0 zeroconf==0.154.0 ifaddr==0.2.0
python -I -B tests/ha_smoke.py
```

For the lower tested version, replace `2026.12.4` with `2026.12.0` in another fresh environment. The test covers the MQTT prerequisite, duplicate entries, options, live occupancy and event entities, retained and invalid packets, rejoining, simultaneous tracks, diagnostics, detection loss, broker restart, expiry, reload and removal. A broker disconnect warning is expected when the test deliberately stops Mosquitto. An assertion or logged error fails the check. The single publish-to-bus sample checks the test harness only.

## Local packaging

From a clean Git checkout, run `python -I -B src/package_release.py`. It produces the install ZIP, source ZIP, standalone bilingual HTML replay and `SHA256SUMS` under `dist/`. The install ZIP contains one integration directory. Online Marketplace installation and catalog review require separate checks.
