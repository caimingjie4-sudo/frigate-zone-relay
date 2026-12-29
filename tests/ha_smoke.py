"""Exercise an installed component with a temporary HA instance and private broker.

Run separately with Home Assistant Core and Mosquitto 2 installed on Linux.
All configuration is temporary. Do not point this script at an existing broker.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import shutil
import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import paho.mqtt.client as paho
from homeassistant import bootstrap, loader
from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

LOOPBACK = "127.0.0.1"
DOMAIN = "zone_relay"
CONFIG = {"prefix": "lab/relay", "camera": "demo_cam", "zone": "entry"}
OPTIONS = {"grace": 1, "max_age": 5, "stale": 10}
ROOT = Path(__file__).resolve().parents[1]


def local_only(event, args):
    """Reject any non-loopback IPv4 or IPv6 socket connection or listener in this process."""
    if event in ("socket.connect", "socket.bind", "socket.sendto"):
        sock, address = args[0], args[-1]
        # Paho binds its outbound TCP client to an ephemeral source port.
        # The connect hook below still checks every destination.
        if (
            event == "socket.bind"
            and address == ("", 0)
            and sock.type == socket.SOCK_STREAM
        ):
            return
        if (
            sock.family in (socket.AF_INET, socket.AF_INET6)
            and not ipaddress.ip_address(address[0]).is_loopback
        ):
            raise PermissionError("Smoke tests permit only loopback addresses")


def free_port():
    with socket.socket() as s:
        s.bind((LOOPBACK, 0))
        return s.getsockname()[1]


class Broker:
    """Local test broker. Stop only the child process started by this test."""

    def __init__(self, folder):
        self.port = free_port()
        self.conf = folder / "mosquitto.conf"
        self.conf.write_text(
            f"listener {self.port} {LOOPBACK}\nallow_anonymous true\npersistence false\n",
            encoding="ascii",
        )
        self.proc = None

    async def start(self):
        self.proc = await asyncio.create_subprocess_exec(
            "mosquitto",
            "-c",
            str(self.conf),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        for _ in range(80):
            if self.proc.returncode is not None:
                raise RuntimeError("Test broker could not start")
            try:
                _, writer = await asyncio.open_connection(LOOPBACK, self.port)
                writer.close()
                await writer.wait_closed()
                return
            except OSError:
                await asyncio.sleep(0.05)
        raise TimeoutError("Test broker did not start")

    async def stop(self):
        if self.proc and self.proc.returncode is None:
            self.proc.terminate()
            await asyncio.wait_for(self.proc.wait(), 5)


@contextmanager
def publisher(port, birth=None):
    client = paho.Client(paho.CallbackAPIVersion.VERSION2)
    if birth is not None:
        loop = asyncio.get_running_loop()

        def on_message(_client, _data, msg):
            if msg.topic == "homeassistant/status" and msg.payload == b"online":
                loop.call_soon_threadsafe(birth.set)

        client.on_message = on_message
    client.connect(LOOPBACK, port)
    if birth is not None:
        client.subscribe("homeassistant/status")
    client.loop_start()
    try:

        def send(topic, value, retained):
            msg = client.publish(
                "lab/relay/" + topic,
                value if isinstance(value, (str, bytes)) else json.dumps(value),
                qos=1,
                retain=retained,
            )
            msg.wait_for_publish(timeout=3)
            assert msg.is_published()

        async def publish(topic, value, retained=False):
            await asyncio.to_thread(send, topic, value, retained)
            await asyncio.sleep(0.09)

        yield publish
    finally:
        client.disconnect()
        client.loop_stop()


async def until(condition, reason, timeout=8):
    try:
        async with asyncio.timeout(timeout):
            while not condition():
                await asyncio.sleep(0.04)
    except TimeoutError as ex:
        raise AssertionError(reason) from ex


def event(track, kind="new", inside=True, x=10, at=None, start=None):
    when = time.time() if at is None else at
    after = {
        "camera": "demo_cam",
        "label": "person",
        "id": track,
        "frame_time": when,
        "start_time": when if start is None else start,
        "false_positive": False,
        "current_zones": ["entry"] if inside else [],
        "entered_zones": ["entry"],
        "box": [x, 10, x + 90, 200],
        "end_time": when if kind == "end" else None,
    }
    return {"type": kind, "before": dict(after), "after": after}


async def add_broker(hass, broker):
    flow = await hass.config_entries.flow.async_init("mqtt", context={"source": "user"})
    assert flow["type"] == "form", flow.get("errors")
    form = {
        "broker": LOOPBACK,
        "port": broker.port,
        "other_settings": {"set_client_cert": False, "set_ca_cert": "off"},
    }
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], form)
    assert result["type"] == "create_entry", result.get("errors")
    await hass.async_block_till_done()
    assert result["result"].state == ConfigEntryState.LOADED
    await until(lambda: mqtt.is_connected(hass), "MQTT did not connect")
    print("Real MQTT connection established", flush=True)
    return result["result"]


async def add_zone(hass, check_errors):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] == "form", flow.get("reason")
    if check_errors:
        bad = await hass.config_entries.flow.async_configure(
            flow["flow_id"], CONFIG | {"prefix": "lab/+"}
        )
        assert bad["errors"] == {"prefix": "prefix"}
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], CONFIG)
    assert result["type"] == "create_entry", result.get("errors")
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state == ConfigEntryState.LOADED, entry.state
    return entry


async def check(hass, broker):
    missing = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert missing.get("reason") == "mqtt_missing", missing.get("reason")
    alerts = []
    receipts = []

    @callback
    def receive(message):
        alerts.append(message.data)
        receipts.append(time.perf_counter_ns())

    hass.bus.async_listen("zone_relay_entry", receive)
    birth = asyncio.Event()
    with publisher(broker.port, birth) as publish:
        mqtt_entry = await add_broker(hass, broker)
        await publish("events", event("old-retained"), True)
        await publish("available", "online", True)
        await publish("demo_cam/status/detect", "online", True)
        entry = await add_zone(hass, True)
        duplicate = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}, data=CONFIG
        )
        assert duplicate["reason"] == "already_configured"
        options = await hass.config_entries.options.async_init(entry.entry_id)
        invalid = await hass.config_entries.options.async_configure(
            options["flow_id"], OPTIONS | {"max_age": 18}
        )
        assert invalid["errors"] == {"stale": "stale_too_short"}
        saved = await hass.config_entries.options.async_configure(
            options["flow_id"], OPTIONS
        )
        assert saved["type"] == "create_entry"
        await hass.async_block_till_done()
        assert dict(entry.options) == OPTIONS
        reg = er.async_get(hass)
        ids = [
            e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)
        ]
        assert len(ids) == 2, ids
        binary = next(e for e in ids if e.startswith("binary_sensor."))
        edge = next(e for e in ids if e.startswith("event."))

        def state():
            return hass.states.get(binary).state

        await until(
            lambda: (
                entry.runtime_data.diagnostics()["counts"].get("event_retained") == 1
            ),
            "No retained packet received by the loaded entry",
        )
        assert not alerts and state() == "unknown"
        print("Configuration, options, registry and retained message OK", flush=True)
        await publish("events", b"{bad-json")
        first = event("synthetic-one")
        sent = time.perf_counter_ns()
        await publish("events", first)
        await until(lambda: len(alerts) == 1, "First entry missing")
        print(
            f"First synthetic publish call to HA bus: {(receipts[0] - sent) / 1e6:.2f} ms"
        )
        assert not entry.runtime_data.snapshot.alert
        assert state() == "on"
        assert hass.states.get(edge).attributes["event_type"] == "entry"
        assert alerts[0] == {"entity_id": edge, "tracks": 1, "decision": "entered"}
        await publish("events", first)
        await publish("events", event("synthetic-one", "end"))
        assert hass.states.get(binary).attributes["phase"] == "holding"
        await publish("events", event("synthetic-two", x=12))
        assert hass.states.get(binary).attributes["decision"] == "rejoined"
        assert len(alerts) == 1
        await publish("events", event("synthetic-three", x=420))
        assert len(alerts) == 2 and alerts[-1]["tracks"] == 2 and state() == "on"
        await publish("events", event("synthetic-two", "update", inside=False))
        assert state() == "on"
        await publish("events", event("synthetic-three", "end", x=420))
        await until(lambda: state() == "off", "Activation did not end")
        await publish("events", event("late", at=time.time() - 45))
        assert len(alerts) == 2 and state() == "off"
        await publish("demo_cam/status/detect", "offline", True)
        assert state() == "unavailable"
        await publish("demo_cam/status/detect", "online", True)
        assert state() == "unknown"
        await publish("events", event("synthetic-four"))
        assert len(alerts) == 3 and state() == "on"
        await publish("available", "stopped", True)
        assert state() == "unavailable"
        await publish("available", "online", True)
        await publish("events", first)
        assert len(alerts) == 3 and state() == "unknown"
        from custom_components.zone_relay.diagnostics import (
            async_get_config_entry_diagnostics,
        )

        diag = await async_get_config_entry_diagnostics(hass, entry)
        assert diag["counts"]["rejoined"] == 1 and diag["counts"]["entries"] == 3
        for forbidden in (
            "synthetic-one",
            "demo_cam",
            "lab/relay",
            "frame_time",
            "current_zones",
        ):
            assert forbidden not in json.dumps(diag)
        print("Live decisions and limited diagnostics OK", flush=True)
        # Cut the connection only after HA has sent its initial birth message.
        await until(birth.is_set, "MQTT initialization incomplete", timeout=16)
    await broker.stop()
    await until(lambda: state() == "unavailable", "Broker loss was not propagated")
    await broker.start()
    await until(
        lambda: mqtt.is_connected(hass) and state() == "unknown",
        "No recovery after broker restart",
        timeout=35,
    )
    with publisher(broker.port) as publish:
        await asyncio.sleep(0.45)
        await publish("events", event("after-restart"))
        await until(lambda: len(alerts) == 4, "Fresh entry after reconnect missing")
        await until(
            lambda: state() == "unknown", "Stale state did not expire", timeout=14
        )
        print("Broker restart and expiry OK", flush=True)
        prior_to_reload = event("delayed-pre-reload")
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert state() == "unknown" and len(alerts) == 4
        await asyncio.sleep(0.45)
        await publish("events", prior_to_reload)
        assert len(alerts) == 4 and state() == "unknown"
        assert entry.runtime_data.diagnostics()["counts"]["event_before_reset"] == 1
        await publish("events", event("after-reload"))
        assert len(alerts) == 5
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert all(
            hass.states.get(e) is None or hass.states.get(e).state == "unavailable"
            for e in ids
        )
        await publish("events", event("after-unload"))
        assert len(alerts) == 5
        await hass.config_entries.async_remove(entry.entry_id)
        assert not er.async_entries_for_config_entry(reg, entry.entry_id)
        print("Reload, unload, removal and no replay OK", flush=True)
    assert await hass.config_entries.async_unload(mqtt_entry.entry_id)


async def main(folder):
    config = folder / "config"
    config.mkdir()
    (config / "configuration.yaml").write_text("{}\n", encoding="ascii")
    shutil.copytree(
        ROOT / "custom_components" / DOMAIN,
        config / "custom_components" / DOMAIN,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    broker = Broker(folder)
    hass = HomeAssistant(str(config))
    hass.config.skip_pip = True
    loader.async_setup(hass)
    try:
        await broker.start()
        config_dict = {
            "homeassistant": {"time_zone": "UTC", "unit_system": "metric"},
            "http": {"server_host": [LOOPBACK], "server_port": free_port()},
        }
        # Keep the real loader, platforms and registries without discovery or cloud apps.
        with patch.object(
            bootstrap,
            "DEFAULT_INTEGRATIONS",
            {"binary_sensor", "event", "websocket_api"},
        ):
            assert await bootstrap.async_from_config_dict(config_dict, hass) is hass
        await hass.async_start()
        await check(hass, broker)
    finally:
        await hass.async_stop(force=True)
        await broker.stop()


class ErrorMonitor(logging.Handler):
    """Make asynchronous failures visible to the exit status."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.errors = []

    def emit(self, record):
        self.errors.append(record.name)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    if os.environ.get("SUPERVISOR_TOKEN"):
        raise SystemExit("Run in a clean test environment away from a live HA instance")
    logging.basicConfig(level=logging.WARNING)
    monitor = ErrorMonitor()
    logging.getLogger().addHandler(monitor)
    print("Testing Core", HA_VERSION, flush=True)
    sys.addaudithook(local_only)
    with TemporaryDirectory(prefix="zone-relay-test-") as directory:
        asyncio.run(main(Path(directory)))
    assert not monitor.errors, monitor.errors
    print("PASS: isolated Home Assistant Core and MQTT")
