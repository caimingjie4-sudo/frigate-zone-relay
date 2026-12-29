"""Local, receipt-clock driven evaluation of Frigate person events."""

import json
from dataclasses import dataclass

_MAX_PAYLOAD = 256 * 1024
_MAX_IDENTIFIERS = 512
_MAX_NAME_LENGTH = 128
_MAX_ID_LENGTH = 256
_MAX_ZONES = 64
_MAX_TIMESTAMP = 253402300799  # Last whole second of year 9999.
_MAX_COORDINATE = 1_000_000
_FUTURE_TOLERANCE = 2.0
_MATCH_OVERLAP = 0.5
_EVENT_ORDER = {"new": 0, "update": 1, "end": 2}
_HEALTH_REASONS = {
    "broker": "broker_offline",
    "available": "frigate_offline",
    "detect": "detect_offline",
}

Box = tuple[float, float, float, float]


def _number(value, minimum, maximum) -> bool:
    return type(value) in (int, float) and minimum <= value <= maximum


def _name(value, maximum=_MAX_NAME_LENGTH) -> bool:
    return type(value) is str and 0 < len(value) <= maximum and bool(value.strip())


@dataclass(frozen=True, slots=True)
class Settings:
    camera: str
    zone: str
    grace: float = 4.0
    max_age: float = 15.0
    stale: float = 180.0

    def __post_init__(self):
        if not _name(self.camera) or not _name(self.zone):
            raise ValueError(
                "camera and zone must be nonempty names up to 128 characters"
            )
        for name, minimum, maximum in (
            ("grace", 0, 30),
            ("max_age", 1, 120),
            ("stale", 10, 3600),
        ):
            if not _number(getattr(self, name), minimum, maximum):
                raise ValueError(
                    f"{name} must be between {minimum} and {maximum} seconds"
                )


@dataclass(frozen=True, slots=True)
class Snapshot:
    state: str
    alert: bool
    reason: str
    count: int
    available: bool | None
    detect: bool | None
    broker: bool | None


@dataclass(frozen=True, slots=True)
class _Event:
    kind: str
    track_id: str
    at: float
    started: float
    inside: bool
    box: Box | None
    previously_outside: bool
    before_at: float | None

    @property
    def version(self) -> tuple[float, int]:
        return self.at, _EVENT_ORDER[self.kind]


@dataclass(frozen=True, slots=True)
class _Seen:
    version: tuple[float, int]
    closed: bool
    until: float


@dataclass(frozen=True, slots=True)
class _Track:
    inside: bool
    box: Box | None
    at: float
    received: float


@dataclass(frozen=True, slots=True)
class _Hold:
    box: Box | None
    at: float
    until: float


def _decode(payload):
    if type(payload) is dict:
        return payload
    if type(payload) not in (str, bytes) or len(payload) > _MAX_PAYLOAD:
        return None
    try:
        return json.loads(payload)
    except (ValueError, RecursionError):
        return None


def _online(kind: str, payload) -> bool | None:
    if type(payload) not in (str, bytes) or len(payload) > 32:
        return None
    if type(payload) is bytes:
        try:
            payload = payload.decode("ascii")
        except UnicodeDecodeError:
            return None
    value = payload.strip().lower()
    if value == "online":
        return True
    if value == "offline" or (kind == "available" and value == "stopped"):
        return False
    return None


def _zone_membership(value, zone: str) -> bool | None:
    if type(value) is not list or len(value) > _MAX_ZONES:
        return None
    if any(not _name(item) for item in value):
        return None
    return zone in value


def _box(value) -> Box | None:
    if type(value) not in (list, tuple) or len(value) != 4:
        return None
    if not all(_number(coordinate, 0, _MAX_COORDINATE) for coordinate in value):
        return None
    left, top, right, bottom = value
    if left >= right or top >= bottom:
        return None
    return float(left), float(top), float(right), float(bottom)


def _overlap(first: Box, second: Box) -> float:
    x1, y1, x2, y2 = first
    a1, b1, a2, b2 = second
    width = max(0.0, min(x2, a2) - max(x1, a1))
    height = max(0.0, min(y2, b2) - max(y1, b1))
    shared = width * height
    if shared == 0:
        return 0.0
    total = (x2 - x1) * (y2 - y1) + (a2 - a1) * (b2 - b1) - shared
    return shared / total


def _before_outside(
    before, after: dict, settings: Settings, at: float
) -> tuple[bool, float | None]:
    if type(before) is not dict:
        return False, None
    if any(
        key in before and before[key] != after[key] for key in ("camera", "label", "id")
    ):
        return False, None
    frame_time = before.get("frame_time")
    if frame_time is not None and not _number(frame_time, 0, at):
        return False, None
    return _zone_membership(
        before.get("current_zones"), settings.zone
    ) is False, frame_time


def _parse_event(payload, settings: Settings) -> tuple[_Event | None, str]:
    message = _decode(payload)
    if type(message) is not dict:
        return None, "event_invalid"
    kind = message.get("type")
    after = message.get("after")
    if type(kind) is not str or kind not in _EVENT_ORDER or type(after) is not dict:
        return None, "event_invalid"
    camera = after.get("camera")
    label = after.get("label")
    if not _name(camera) or not _name(label):
        return None, "event_invalid"
    if camera != settings.camera or label != "person":
        return None, "event_irrelevant"
    false_positive = after.get("false_positive", False)
    if type(false_positive) is not bool:
        return None, "event_invalid"
    if false_positive:
        return None, "event_irrelevant"
    track_id = after.get("id")
    frame_time = after.get("frame_time")
    end_time = after.get("end_time")
    start_time = after.get("start_time", frame_time)
    at = end_time if kind == "end" and end_time is not None else frame_time
    inside = _zone_membership(after.get("current_zones"), settings.zone)
    if (
        not _name(track_id, _MAX_ID_LENGTH)
        or not _number(frame_time, 0, _MAX_TIMESTAMP)
        or not _number(at, 0, _MAX_TIMESTAMP)
        or not _number(start_time, 0, frame_time)
        or inside is None
    ):
        return None, "event_invalid"
    previously_outside, before_at = _before_outside(
        message.get("before"), after, settings, at
    )
    return _Event(
        kind=kind,
        track_id=track_id,
        at=float(at),
        started=float(start_time),
        inside=inside,
        box=_box(after.get("box")),
        previously_outside=previously_outside,
        before_at=before_at,
    ), ""


class Engine:
    """Evaluate one camera and zone. Callers serialize receipt and timer callbacks."""

    def __init__(self, settings: Settings, *, started_at: float | None = None):
        if started_at is not None and not _number(started_at, 0, _MAX_TIMESTAMP):
            raise ValueError("started_at must be a valid Unix timestamp")
        self.settings = settings
        self._clock = -1.0 if started_at is None else started_at
        self._event_floor = self._clock
        self._last_observed: float | None = None
        self._has_evidence = False
        self._health: dict[str, bool] = {}
        self._tracks: dict[str, _Track] = {}
        self._holds: dict[str, _Hold] = {}
        self._seen: dict[str, _Seen] = {}
        self._reason = "startup"
        self._snapshot = self._result()

    @property
    def snapshot(self) -> Snapshot:
        """Return the immutable verdict published by the most recent call."""
        return self._snapshot

    def feed(self, kind: str, payload, now: float, retained: bool = False) -> Snapshot:
        """Ingest one decoded MQTT topic kind at the supplied receipt time."""
        if not self._advance(now):
            return self._result("invalid_clock")
        if type(kind) is not str:
            return self._result("unsupported_kind")
        if kind in _HEALTH_REASONS:
            return self._status(kind, payload)
        if kind != "events":
            return self._result("unsupported_kind")
        if retained:
            return self._result("event_retained")
        if self._blocked_reason():
            return self._result()
        event, reason = _parse_event(payload, self.settings)
        if event is None:
            return self._result(reason)
        return self._accept(event)

    def tick(self, now: float) -> Snapshot:
        """Expire accumulated evidence using the supplied clock."""
        return self._result() if self._advance(now) else self._result("invalid_clock")

    def _blocked_reason(self) -> str | None:
        for kind, reason in _HEALTH_REASONS.items():
            if self._health.get(kind) is False:
                return reason
        return None

    def _result(self, reason: str | None = None, alert: bool = False) -> Snapshot:
        inside = sum(track.inside for track in self._tracks.values())
        blocked = self._blocked_reason()
        if blocked:
            state = "unknown"
        elif inside:
            state = "occupied"
        elif self._holds:
            state = "holding"
        elif self._has_evidence:
            state = "clear"
        else:
            state = "unknown"
        self._snapshot = Snapshot(
            state=state,
            alert=alert,
            reason=reason or blocked or self._reason,
            count=inside + len(self._holds),
            available=self._health.get("available"),
            detect=self._health.get("detect"),
            broker=self._health.get("broker"),
        )
        return self._snapshot

    def _invalidate(self, floor: float, reason: str) -> None:
        self._event_floor = max(self._event_floor, floor)
        self._tracks.clear()
        self._holds.clear()
        self._last_observed = None
        self._has_evidence = False
        self._reason = reason

    def _advance(self, now: float) -> bool:
        if not _number(now, 0, _MAX_TIMESTAMP) or now < self._clock:
            return False
        self._clock = now
        if (
            self._last_observed is not None
            and now >= self._last_observed + self.settings.stale
        ):
            self._invalidate(self._last_observed + self.settings.stale, "stale")
        else:
            self._expire_tracks(now)
        expired_ids = [
            track_id
            for track_id, seen in self._seen.items()
            if track_id not in self._tracks
            and track_id not in self._holds
            and now > seen.until
        ]
        for track_id in expired_ids:
            del self._seen[track_id]
        return True

    def _expire_tracks(self, now: float) -> None:
        expired_holds = [
            track_id for track_id, hold in self._holds.items() if now >= hold.until
        ]
        for track_id in expired_holds:
            del self._holds[track_id]
        if expired_holds:
            self._reason = "holding_expired"
        expired_tracks = [
            track_id
            for track_id, track in self._tracks.items()
            if now >= track.received + self.settings.stale
        ]
        for track_id in expired_tracks:
            track = self._tracks.pop(track_id)
            floor = max(track.at, track.received + self.settings.stale)
            self._seen[track_id] = _Seen(
                (floor, _EVENT_ORDER["end"]),
                closed=False,
                until=floor + self.settings.max_age,
            )
            if track.inside:
                self._has_evidence = False
                self._reason = "track_stale"

    def _status(self, kind: str, payload) -> Snapshot:
        online = _online(kind, payload)
        if online is None:
            return self._result("status_invalid")
        previous = self._health.get(kind)
        self._health[kind] = online
        if previous is not online and (not online or previous is False):
            self._invalidate(self._clock, "awaiting_event")
        elif self._reason == "startup":
            self._reason = "awaiting_event"
        return self._result()

    def _accept(self, event: _Event) -> Snapshot:
        if event.at > self._clock + _FUTURE_TOLERANCE:
            return self._result("event_future")
        if event.at < self._clock - self.settings.max_age:
            return self._result("event_old")
        if event.at <= self._event_floor:
            return self._result("event_before_reset")
        seen = self._seen.get(event.track_id)
        if seen and (seen.closed or event.version <= seen.version):
            return self._result("event_out_of_order")
        if not seen and len(self._seen) >= _MAX_IDENTIFIERS:
            self._invalidate(self._clock, "capacity_exceeded")
            return self._result()

        ended = event.kind == "end"
        self._seen[event.track_id] = _Seen(
            event.version,
            closed=ended,
            until=max(self._clock, event.at) + self.settings.max_age,
        )
        previous = self._tracks.get(event.track_id)
        if ended and previous is None:
            return self._result("event_untracked_end")
        self._last_observed = self._clock
        self._has_evidence = True

        if ended:
            self._finish(event, previous)
            return self._result()
        self._tracks[event.track_id] = _Track(
            event.inside, event.box, event.at, self._clock
        )
        if not event.inside:
            self._reason = "exited" if previous and previous.inside else "outside"
            return self._result()

        if previous is None:
            floor = (
                max(self._event_floor, seen.version[0]) if seen else self._event_floor
            )
            if event.kind == "new":
                entered = event.started > floor
            else:
                fresh_before = floor < 0 or (
                    event.before_at is not None and event.before_at > floor
                )
                entered = event.previously_outside and fresh_before
        else:
            observed_exit = (
                event.previously_outside
                and event.before_at is not None
                and event.before_at > previous.at
            )
            entered = not previous.inside or observed_exit
        if not entered:
            self._reason = "inside"
            return self._result()
        # Some "new" packets carry an earlier outside frame for this very track.
        # A witnessed crossing is stronger evidence than box overlap.
        crossing = (
            event.previously_outside
            and event.before_at is not None
            and event.started <= event.before_at < event.at
        )
        if previous is None and seen is None and event.kind == "new" and not crossing:
            matched, reason = self._match_hold(event)
            self._reason = reason
            return self._result(alert=not matched)
        self._reason = "entered"
        return self._result(alert=True)

    def _finish(self, event: _Event, previous: _Track) -> None:
        del self._tracks[event.track_id]
        if previous.inside and event.inside and self.settings.grace > 0:
            box = event.box
            if box is None and event.at - previous.at <= self.settings.grace:
                box = previous.box
            self._holds[event.track_id] = _Hold(
                box, event.at, self._clock + self.settings.grace
            )
            self._reason = "track_ended"
        else:
            self._reason = "exited" if previous.inside else "outside"

    def _match_hold(self, event: _Event) -> tuple[bool, str]:
        candidates = {
            track_id: hold
            for track_id, hold in self._holds.items()
            if hold.at <= event.started and event.at - hold.at <= self.settings.grace
        }
        if not candidates:
            return False, "entered"
        if event.box is None or any(hold.box is None for hold in candidates.values()):
            return False, "entered_no_box"
        matches = [
            track_id
            for track_id, hold in candidates.items()
            if _overlap(event.box, hold.box) >= _MATCH_OVERLAP
        ]
        if not matches:
            return False, "entered"
        if len(matches) > 1 or any(
            track_id != event.track_id
            and track.inside
            and (track.box is None or _overlap(event.box, track.box) >= _MATCH_OVERLAP)
            for track_id, track in self._tracks.items()
        ):
            return False, "entered_ambiguous"
        del self._holds[matches[0]]
        return True, "rejoined"
