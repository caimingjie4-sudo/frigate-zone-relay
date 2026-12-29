"""Render the checked-in synthetic examples. No network, HA or MQTT client required."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "zone_relay"
sys.path.insert(0, str(COMPONENT))
from engine import Engine, Settings

EPOCH = 1_700_000_000
CONFIG = Settings("demo_cam", "entry")
POLICIES = ("track", "review", "quiet", "relay")
GRACES = (0, 2, 4, 8)
QUIET = 120


def fixtures() -> list[dict]:
    return json.loads(
        (ROOT / "examples" / "scenarios.json").read_text(encoding="utf-8")
    )


def expand(case: dict) -> list[dict]:
    """Generate synthetic packets without exposing truth labels to the decision rules."""
    last: dict[str, dict] = {}
    reviews: dict[str, dict] = {}
    packets = []
    for step in case["steps"]:
        op = step["op"]
        now = EPOCH + step["t"]
        packet = {"at": now, "retained": step.get("retain", False)}
        if op == "tick":
            packet.update(kind="tick", payload=None)
        elif op in ("online", "offline"):
            packet.update(kind="broker", payload=op)
        else:
            ident = step["id"]
            source = EPOCH + step.get("source", step["t"] - 0.2)
            prev = last.get(ident)
            track = {
                "camera": CONFIG.camera,
                "id": ident,
                "label": "person",
                "frame_time": source,
                "start_time": prev["start_time"] if prev else source,
                "end_time": source if op == "end" else None,
                "false_positive": False,
                "current_zones": [] if op == "exit" else [CONFIG.zone],
                "entered_zones": [CONFIG.zone],
            }
            if "x" in step:
                track["box"] = [step["x"], 94, step["x"] + 78, 238]
            kind = "update" if op == "exit" else op
            payload = {
                "type": kind,
                "after": track,
                "before": prev if prev and prev["frame_time"] < source else track,
            }
            packet.update(kind="events", payload=payload)
            if prev is None or source > prev["frame_time"]:
                last[ident] = track
            if "review" in step:
                rid = step["review"]
                prior = reviews.get(rid)
                detections = prior["data"]["detections"] + [ident] if prior else [ident]
                review = {
                    "id": rid,
                    "camera": CONFIG.camera,
                    "severity": "alert",
                    "start_time": prior["start_time"] if prior else source,
                    "end_time": None,
                    "data": {
                        "detections": detections,
                        "objects": ["person"],
                        "zones": [CONFIG.zone],
                    },
                }
                packet["review"] = {
                    "type": "update" if prior else "new",
                    "before": prior or review,
                    "after": review,
                }
                reviews[rid] = review
        packets.append(packet)
    return packets


def evaluate(engine, packet):
    if packet["kind"] == "tick":
        return engine.tick(packet["at"])
    body = packet["payload"]
    if packet["kind"] == "events":
        body = json.dumps(body).encode("utf-8")
    return engine.feed(packet["kind"], body, packet["at"], packet["retained"])


def references(packets):
    """Small grouping controls. These do not invoke Frigate or third-party blueprints."""
    gate = Engine(Settings(CONFIG.camera, CONFIG.zone, grace=0))
    seen_tracks: set[str] = set()
    seen_reviews: set[str] = set()
    quiet_until = 0
    for packet in packets:
        signals = {"track": False, "review": False, "quiet": False}
        # Use the same freshness, health, zone and transition checks before grouping.
        if evaluate(gate, packet).alert:
            ident = packet["payload"]["after"]["id"]
            signals["track"] = ident not in seen_tracks
            seen_tracks.add(ident)
            signals["quiet"] = packet["at"] >= quiet_until
            quiet_until = packet["at"] + QUIET
        if packet.get("review"):
            review = packet["review"]["after"]
            data = review["data"]
            if (
                review["camera"] == CONFIG.camera
                and review["severity"] == "alert"
                and CONFIG.zone in data["zones"]
                and "person" in data["objects"]
            ):
                signals["review"] = review["id"] not in seen_reviews
                seen_reviews.add(review["id"])
        yield signals


def metrics(steps, truth, policy):
    matched = set()
    delays = []
    duplicates = false = alerts = 0
    for row in steps:
        if not row["signals"][policy]:
            continue
        alerts += 1
        key = row.get("visit")
        if key not in truth or row["t"] < truth[key]:
            false += 1
        elif key in matched:
            duplicates += 1
        else:
            matched.add(key)
            delays.append(round(1000 * (row["t"] - truth[key])))
    return {
        "visits": len(truth),
        "hits": len(matched),
        "alerts": alerts,
        "duplicate": duplicates,
        "missed": len(truth) - len(matched),
        "unmatched": false,
        "delays_ms": delays,
    }


def timeline(case, packets, controls, grace):
    engine = Engine(Settings(CONFIG.camera, CONFIG.zone, grace=grace))
    rows = []
    # These stand-ins are for the diagram only. The engine never sees the drawings.
    drawings = {}
    for step, packet, baseline in zip(case["steps"], packets, controls, strict=True):
        snap = evaluate(engine, packet)
        online = False not in (snap.broker, snap.detect, snap.available)
        if snap.state in ("unknown", "clear"):
            drawings.clear()
        drawings = {
            k: v
            for k, v in drawings.items()
            if v.get("until", float("inf")) > step["t"]
        }
        if (
            packet["kind"] == "events"
            and not snap.reason.startswith("event_")
            and online
        ):
            ident = step["id"]
            if snap.reason == "rejoined":
                # All examples with a join have just one pending track.
                drawings = {k: v for k, v in drawings.items() if "until" not in v}
            if step["op"] == "exit" or (step["op"] == "end" and grace == 0):
                drawings.pop(ident, None)
            elif snap.state in ("occupied", "holding"):
                drawings[ident] = {"id": ident, "x": step.get("x")}
                if step["op"] == "end":
                    drawings[ident]["until"] = step["t"] + grace
        rows.append(
            {
                "t": step["t"],
                "op": step["op"],
                "id": step.get("id"),
                "visit": step.get("visit"),
                "state": snap.state if online else "unavailable",
                "count": snap.count,
                "reason": snap.reason,
                "tracks": list(drawings.values()),
                "signals": {**baseline, "relay": snap.alert},
                "gap": step.get("gap", False),
            }
        )
    scores = {name: metrics(rows, case["truth"], name) for name in POLICIES}
    return {"rows": rows, "scores": scores}


def summarize(cases, grace):
    samples = [c["runs"][str(grace)] for c in cases]
    rows = [row for run in samples for row in run["rows"]]
    result = {}
    for name in POLICIES:
        scores = [run["scores"][name] for run in samples]
        totals = {
            k: sum(score[k] for score in scores)
            for k in ("visits", "hits", "alerts", "duplicate", "missed", "unmatched")
        }
        delays = [value for score in scores for value in score["delays_ms"]]
        result[name] = {
            **totals,
            "median_ms": median(delays) if delays else None,
            "max_ms": max(delays, default=None),
        }
    return {
        "cases": len(samples),
        "steps": len(rows),
        "gap_samples": sum(r["gap"] for r in rows),
        "false_clear": sum(r["gap"] and r["state"] == "clear" for r in rows),
        "scores": result,
    }


def report():
    cases = []
    for case in fixtures():
        packets = expand(case)
        controls = list(references(packets))
        runs = {str(g): timeline(case, packets, controls, g) for g in GRACES}
        cases.append(
            {k: v for k, v in case.items() if k != "steps"}
            | {"packets": packets, "runs": runs}
        )
    groups = {
        "standard": [c for c in cases if not c.get("boundary")],
        "boundary": [c for c in cases if c.get("boundary")],
        "all": cases,
    }
    summary = {k: {str(g): summarize(v, g) for g in GRACES} for k, v in groups.items()}
    version = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))[
        "version"
    ]
    return {
        "version": version,
        "synthetic": True,
        "grace": int(CONFIG.grace),
        "quiet": QUIET,
        "cases": cases,
        "summary": summary,
    }


def render(data, lang="en"):
    def source(name):
        return (ROOT / "src" / name).read_text(encoding="utf-8")

    template = source("report.html").replace("{{ICON}}", source("icon.svg"))
    template = template.replace(
        "{{LICENSE}}", (ROOT / "LICENSE").read_text(encoding="utf-8")
    )
    template = template.replace("{{STYLE}}", source("report.css")).replace(
        "{{SCRIPT}}", source("report.js")
    )
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    blob = blob.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return template.replace("{{LANG}}", lang).replace("{{REPORT}}", blob)


def write_outputs(data, directory: Path, lang: str):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "index.html").write_text(
        render(data, lang), encoding="utf-8", newline="\n"
    )
    (directory / "report.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    with (directory / "events.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "scenario",
                "boundary",
                "grace_s",
                "at_s",
                "operation",
                "track",
                "visit",
                "gap",
                "state",
                "reason",
                "count",
                *POLICIES,
            ]
        )
        for case in data["cases"]:
            for grace, run in case["runs"].items():
                for r in run["rows"]:
                    writer.writerow(
                        [
                            case["key"],
                            int(case.get("boundary", False)),
                            grace,
                            r["t"],
                            r["op"],
                            r["id"],
                            r["visit"],
                            int(r["gap"]),
                            r["state"],
                            r["reason"],
                            r["count"],
                            *(int(r["signals"][k]) for k in POLICIES),
                        ]
                    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, help="write index.html, report.json and events.csv"
    )
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    args = parser.parse_args()
    data = report()
    print("Synthetic examples. All delays come from the scripted clock.")
    for key, group in data["summary"].items():
        summary = group[str(data["grace"])]
        print(
            f"{key} | {summary['cases']} cases | false clear {summary['false_clear']}/{summary['gap_samples']} gap samples"
        )
        for name, m in summary["scores"].items():
            print(
                f"  {name:7} {m['hits']}/{m['visits']} matched, {m['duplicate']} duplicate, "
                f"{m['missed']} missed, {m['unmatched']} unmatched, median {m['median_ms']} ms"
            )
    if args.out:
        write_outputs(data, args.out, args.lang)
        print("Wrote index.html, report.json and events.csv")


if __name__ == "__main__":
    main()
