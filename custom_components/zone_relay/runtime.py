"""One MQTT consumer per configured zone. No frames, history, files or outgoing MQTT."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta
from time import time

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import DEFAULTS
from .engine import Engine, Settings, Snapshot

type RelayConfigEntry = ConfigEntry[RelayRuntime]
type Listener = Callable[[Snapshot], None]


class RelayRuntime:
    """Keep the event loop as the sole owner of the temporal state."""

    def __init__(self, entry: RelayConfigEntry) -> None:
        self._prefix = entry.data["prefix"]
        self._engine = Engine(
            Settings(
                camera=entry.data["camera"],
                zone=entry.data["zone"],
                **{**DEFAULTS, **entry.options},
            ),
            started_at=time(),
        )
        self._listeners: list[Listener] = []
        self._unload = ExitStack()
        self._closed = False
        self._snapshot = self._engine.snapshot
        self._counters: Counter[str] = Counter()

    @property
    def snapshot(self) -> Snapshot:
        return self._snapshot

    def diagnostics(self) -> dict:
        """Only fixed labels and counts. Exclude source identifiers and times."""
        snap = self._snapshot
        return {
            "phase": snap.state,
            "decision": snap.reason,
            "tracks": snap.count,
            "mqtt": snap.broker,
            "frigate": snap.available,
            "detect": snap.detect,
            "counts": dict(self._counters),
        }

    @callback
    def listen(self, listener: Listener) -> Callable[[], None]:
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    @callback
    def _deliver(self, snap: Snapshot, *, from_event: bool = False) -> None:
        """Send alert edges once. Ordinary repeated observations do not write HA state."""
        if self._closed:
            return
        if from_event:
            if snap.alert:
                self._counters["entries"] += 1
            if snap.reason in {
                "event_old",
                "event_future",
                "event_before_reset",
                "event_out_of_order",
                "event_invalid",
                "event_retained",
                "rejoined",
            }:
                self._counters[snap.reason] += 1
        old = self._snapshot
        unchanged = (
            snap.state,
            snap.count,
            snap.broker,
            snap.available,
            snap.detect,
        ) == (old.state, old.count, old.broker, old.available, old.detect)
        if (
            not snap.alert
            and unchanged
            and (
                snap.reason == old.reason
                or snap.reason.startswith("event_")
                or snap.reason in ("status_invalid", "invalid_clock")
            )
        ):
            return
        # An edge only belongs to the callbacks for this particular delivery.
        self._snapshot = replace(snap, alert=False) if snap.alert else snap
        for listener in tuple(self._listeners):
            listener(snap)

    @callback
    def _connection(self, connected: bool) -> None:
        if not self._closed:
            self._deliver(
                self._engine.feed(
                    "broker", "online" if connected else "offline", time()
                )
            )

    @callback
    def _on_tick(self, _now: datetime) -> None:
        if not self._closed:
            self._deliver(self._engine.tick(time()))

    async def start(self, hass: HomeAssistant) -> None:
        """Subscribe to the three exact topics. Preserve the broker's retained flag."""
        from homeassistant.helpers.event import async_track_time_interval

        topics = {
            f"{self._prefix}/available": "available",
            f"{self._prefix}/{self._engine.settings.camera}/status/detect": "detect",
            f"{self._prefix}/events": "events",
        }

        @callback
        def receive(message: mqtt.ReceiveMessage) -> None:
            if self._closed:
                return
            kind = topics[message.topic]
            self._deliver(
                self._engine.feed(
                    kind, message.payload, time(), retained=message.retain
                ),
                from_event=kind == "events",
            )

        self._unload.callback(
            mqtt.async_subscribe_connection_status(hass, self._connection)
        )
        self._connection(mqtt.is_connected(hass))
        for topic in topics:
            self._unload.callback(
                await mqtt.async_subscribe(hass, topic, receive, qos=0, encoding=None)
            )
        self._unload.callback(
            async_track_time_interval(hass, self._on_tick, timedelta(seconds=1))
        )

    @callback
    def close(self) -> None:
        """Remove all listeners and timers, including after a partial setup."""
        self._closed = True
        self._listeners.clear()
        self._unload.close()
