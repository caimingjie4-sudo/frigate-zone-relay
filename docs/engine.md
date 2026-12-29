# Zone Relay event rules

The Python engine evaluates one Frigate camera and one zone for `person` tracks. It can run with Python 3.11 or later and the standard library. The caller serializes event, status, and timer calls and supplies a nondecreasing Unix receipt time in seconds.

## Interface

Pass `Settings(camera, zone, grace=4.0, max_age=15.0, stale=180.0)` to `Engine`. `grace` accepts 0–30 seconds, `max_age` accepts 1–120 seconds, and `stale` accepts 10–3,600 seconds. Call `feed(kind, payload, now, retained=False)` for each input and `tick(now)` to expire evidence during quiet periods. `engine.snapshot` stores the latest immutable result. Use `alert` from the return value of the call that received the event. A subsequent call clears the flag unless it has its own new entry evidence.

| Input kind | Payload |
| --- | --- |
| `events` | Frigate's `new`, `update`, or `end` event as JSON bytes, JSON text, or a decoded dictionary. |
| `available` | Frigate's `online`, `offline`, or `stopped` status. |
| `detect` | The configured camera's `online` or `offline` detection status. |
| `broker` | The caller's `online` or `offline` MQTT connection status. |

| State | Evidence |
| --- | --- |
| `unknown` | Local observation is absent, stale, or interrupted. |
| `clear` | The engine received fresh region evidence and has no current or temporarily held track in the zone. |
| `occupied` | At least one active track is reported in the zone. |
| `holding` | The engine is retaining a recently ended in-zone track during the grace window. |

`count` includes active in-zone tracks and temporary holds. A hold and an independent ongoing track can both contribute to this count during grace. `available`, `detect`, and `broker` are `True` for online, `False` for offline, and `None` until the corresponding status is received. The result contains these diagnostics, the state, the alert flag, and a reason code. Track IDs, coordinates, and raw MQTT values are kept out of results and logs.

## Entry, exit, and tracking continuity

The engine uses the target zone's membership in `after.current_zones`. It alerts when a newly started track is already inside, when a known track moves from outside to inside, or when an initial update shows the same track outside in `before` and inside in `after`. A newer, timestamped `before` outside can establish a re-entry if the outside update was missed. A first update that shows a person already inside establishes occupancy without an alert.

An update outside ends the track's occupancy immediately. An `end` reported outside also removes occupancy immediately. An `end` reported inside opens a hold if the engine previously observed that track inside. A hold begins at receipt of the end and expires after `grace`. With a zero grace period, the track clears immediately. An end for an unobserved track can close that ID for ordering purposes and provides no occupancy evidence on its own.

An in-zone `new` event with a previously unseen ID may replace one hold without a second alert. The source start must be at or after the held track's end, the new frame must be within `grace` of that end, and the hold must still be active at receipt. If the event omits `start_time`, the frame time serves as the start. The new and ended boxes must overlap with an intersection-over-union of at least 0.5. If the end omits a valid box, the engine can use the previous valid track box when the last frame falls within `grace` of the end. It preserves the alert if position is missing, more than one hold matches, or an active in-zone track could also overlap. An observed outside-to-inside movement, a track already alive before the last one ended, and a distant new track each retain their own alerts.

Box overlap estimates continuity between tracker outputs. Two people at the same spot can still look alike to this rule, and a change in camera position or rapid movement can make one person look like two tracks. The engine has no identity evidence. A late `new` that arrives before the matching `end` can also produce a second alert because the ending was unavailable when the event was evaluated.

## Freshness and failure handling

Home Assistant passes the entry load time as `Engine(settings, started_at=...)`. This discards events generated before or at setup, including recent packets delivered again after an options reload. Offline callers can omit the cutoff to replay a full synthetic history. Keep the Frigate and HA clocks synchronized.

Startup remains unknown until a valid target-camera person observation establishes a region state. Frigate's availability and detection messages are status levels. Retained status levels can update the three health flags. A retained `events` message is discarded. An explicit offline flag invalidates state. Recovery from an explicit offline signal requires event times strictly after the recovery receipt time. An entry shown only by evidence from before recovery can restore presence while leaving `alert` false. The initial online status alone leaves existing observations in place.

Event `frame_time` is checked against receipt time, with `max_age` for past frames and two seconds of tolerance for future frames. An end uses `end_time` when supplied. The engine orders events per ID using source time and then `new`, `update`, and `end` at the same time. A rejected duplicate or older frame leaves the state intact and cannot extend freshness. Recent end markers also block late events for ended IDs. A replay that revises source timestamps or changes identifiers can look like a genuine event. The caller and Frigate should use synchronized clocks.

Frigate's object events are observation messages. Quiet periods can occur even when Frigate is online. After `stale` seconds without accepted zone evidence, the engine becomes unknown and waits for a post-expiry event. Each active track has its own timer, so another person's messages cannot keep a silent track alive. An expired inside track is removed. If other tracks still provide current positive evidence, the zone remains occupied or holding. Otherwise, it remains unknown until new observation evidence arrives.

The engine permits up to 512 recent IDs and fails closed to unknown when a new ID would exceed that capacity. Active records, short holds, and recent ID ordering records share that limit. JSON input is limited to 256 KiB for bytes or 256 Ki characters for text, and the examined zone lists, names, IDs, and coordinates have explicit limits. Accepted decoded dictionaries are read without traversing unrelated fields.

## Reason codes

`reason` describes the last call or the most recent state change. For example, a call can report `event_invalid` while an earlier, still-current observation keeps the state `occupied`. A timer call without a new change reports the most recent state reason and returns `alert=False`.

| Reason | Meaning |
| --- | --- |
| `startup` | The engine is awaiting observations for a new session. |
| `awaiting_event` | A health status was established or a connection recovered and useful current observations are pending. |
| `broker_offline` | The caller reported the MQTT connection offline. |
| `frigate_offline` | Frigate reported offline or stopped. |
| `detect_offline` | Detection for the configured camera reported offline. |
| `outside` | A current observation reported the track outside. |
| `inside` | A current observation reported inside without fresh entry evidence. |
| `entered` | A current event supplied independent entry evidence. |
| `entered_no_box` | Entry evidence triggered an alert because position evidence was missing for a plausible match. |
| `entered_ambiguous` | Entry evidence triggered an alert because overlapping candidates made continuity ambiguous. |
| `rejoined` | A new track replaced one recent hold based on timing and box overlap. |
| `exited` | A tracked occupant went outside or ended with grace disabled. |
| `track_ended` | The last reported position of an ending track was inside, starting grace. |
| `holding_expired` | At least one grace interval elapsed. |
| `track_stale` | An in-zone track expired without a newer observation for its ID. |
| `stale` | Region observation evidence expired. |
| `capacity_exceeded` | The record limit was reached and current state was discarded. |
| `event_retained` | The event was delivered with MQTT retain set. |
| `event_invalid` | The event was oversized, malformed, or contained invalid fields needed for evaluation. |
| `event_irrelevant` | The event describes another camera, another label, or a false positive. |
| `event_old` | Source time exceeds the configured maximum age. |
| `event_future` | Source time is more than two seconds ahead of receipt. |
| `event_before_reset` | Source time is at or before the most recent invalidation or recovery cutoff. |
| `event_out_of_order` | The ID already had this version, a later version, or a recent end. |
| `event_untracked_end` | An end arrived without an active record for that ID. |
| `status_invalid` | The payload was outside the accepted status values. |
| `unsupported_kind` | The caller supplied an unrecognized input kind. |
| `invalid_clock` | The supplied receipt time was invalid or moved backwards. |
