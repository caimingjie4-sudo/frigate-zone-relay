import json
import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "zone_relay")
)
from engine import Engine, Settings

CAMERA = "synthetic_camera"
ZONE = "synthetic_zone"
NEAR = [10, 10, 40, 70]
FAR = [120, 130, 160, 200]


def event(
    kind, track="sample-a", at=100.0, inside=True, box=NEAR, before=None, **fields
):
    after = {
        "id": track,
        "camera": CAMERA,
        "label": "person",
        "frame_time": at,
        "end_time": at if kind == "end" else None,
        "current_zones": [ZONE] if inside else [],
        "entered_zones": [ZONE],
        "false_positive": False,
    }
    if box is not None:
        after["box"] = box
    after.update(fields)
    return {"type": kind, "before": before, "after": after}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(Settings(CAMERA, ZONE))

    def send(self, kind, track="sample-a", at=100.0, now=None, **fields):
        return self.engine.feed(
            "events", event(kind, track, at, **fields), at if now is None else now
        )

    def assert_verdict(self, snapshot, state, count, alert=False, reason=None):
        self.assertEqual(
            (snapshot.state, snapshot.count, snapshot.alert), (state, count, alert)
        )
        if reason is not None:
            self.assertEqual(snapshot.reason, reason)

    def test_starts_unknown_and_snapshot_is_immutable(self):
        initial = self.engine.snapshot
        self.assert_verdict(initial, "unknown", 0, reason="startup")
        with self.assertRaises(FrozenInstanceError):
            initial.state = "clear"
        self.assert_verdict(self.engine.tick(99), "unknown", 0)
        self.assertEqual(initial, self.engine.snapshot)

    def test_reload_rejects_recent_old_events_even_when_not_retained(self):
        self.engine = Engine(Settings(CAMERA, ZONE), started_at=100)
        self.assert_verdict(
            self.send("new", at=99, now=100.5),
            "unknown",
            0,
            reason="event_before_reset",
        )
        self.assert_verdict(
            self.send("new", at=100, now=101), "unknown", 0, reason="event_before_reset"
        )
        self.assert_verdict(
            self.send("new", at=102, start_time=99), "occupied", 1, reason="inside"
        )
        self.assert_verdict(
            self.send("new", "sample-b", at=103), "occupied", 2, True, "entered"
        )
        for invalid in (True, "bad", -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                Engine(Settings(CAMERA, ZONE), started_at=invalid)

    def test_outside_frame_on_new_id_beats_a_nearby_hold(self):
        self.send("new")
        self.send("end", at=101)
        result = self.send(
            "new",
            "sample-b",
            at=103,
            start_time=101.5,
            before={"id": "sample-b", "frame_time": 102, "current_zones": []},
        )
        self.assert_verdict(result, "occupied", 2, True, "entered")

    def test_exact_overlap_threshold_and_just_below(self):
        for offset, want in ((10, False), (10.001, True)):
            with self.subTest(offset=offset):
                self.engine = Engine(Settings(CAMERA, ZONE))
                self.send("new")
                self.send("end", at=101)
                result = self.send(
                    "new", "sample-b", at=102, box=[10 + offset, 10, 40 + offset, 70]
                )
                self.assertEqual(result.alert, want)

    def test_near_future_event_has_no_effect_after_offline(self):
        self.send("new", at=102, now=100)
        self.engine.feed("broker", "offline", 100.1)
        self.engine.feed("broker", "online", 100.2)
        result = self.send("new", at=102, now=100.3)
        self.assert_verdict(result, "unknown", 0, reason="event_out_of_order")

    def test_competing_health_flags_cannot_cancel_each_other(self):
        self.send("new")
        self.engine.feed("detect", "offline", 101)
        self.engine.feed("broker", "offline", 102)
        self.engine.feed("available", "online", 103)
        self.engine.feed("broker", "online", 104)
        self.assert_verdict(
            self.send("new", "sample-b", at=105), "unknown", 0, reason="detect_offline"
        )
        self.engine.feed("detect", "online", 106)
        self.assert_verdict(
            self.send("new", "sample-b", at=105, now=107),
            "unknown",
            0,
            reason="event_before_reset",
        )
        self.assert_verdict(
            self.send("new", "sample-c", at=108), "occupied", 1, True, "entered"
        )

    def test_entry_alert_is_only_for_current_call(self):
        before = self.engine.feed(
            "events", json.dumps(event("new", inside=False)).encode(), 100
        )
        self.assert_verdict(before, "clear", 0, reason="outside")
        entry = self.engine.feed("events", json.dumps(event("update", at=101)), 101)
        self.assert_verdict(entry, "occupied", 1, True, "entered")
        self.assertIs(self.engine.snapshot, entry)
        self.assert_verdict(self.engine.tick(101), "occupied", 1)
        self.assert_verdict(entry, "occupied", 1, True)

    def test_unknown_id_update_requires_transition_for_alert(self):
        first = self.send("update", before={"current_zones": [ZONE]})
        self.assert_verdict(first, "occupied", 1, reason="inside")
        second = self.send("update", "sample-b", at=101, before={"current_zones": []})
        self.assert_verdict(second, "occupied", 2, True, "entered")

    def test_unreliable_before_does_not_add_an_alert(self):
        for item in (
            [],
            {"current_zones": [[]]},
            {"camera": "other", "current_zones": []},
            {"frame_time": True, "current_zones": []},
            {"frame_time": 500, "current_zones": []},
        ):
            with self.subTest(item=item):
                engine = Engine(Settings(CAMERA, ZONE))
                result = engine.feed("events", event("update", before=item), 100)
                self.assert_verdict(result, "occupied", 1, reason="inside")

    def test_explicit_exit_and_reentry_are_distinct(self):
        self.assertTrue(self.send("new").alert)
        self.assert_verdict(
            self.send("update", at=101, inside=False), "clear", 0, reason="exited"
        )
        self.assert_verdict(self.send("update", at=102), "occupied", 1, True, "entered")
        self.assert_verdict(self.send("update", at=103), "occupied", 1, reason="inside")

    def test_an_intervening_exit_can_be_carried_by_before(self):
        self.send("new")
        result = self.send(
            "update", at=103, before={"frame_time": 102, "current_zones": []}
        )
        self.assert_verdict(result, "occupied", 1, True, "entered")
        result = self.send(
            "update", at=104, before={"frame_time": 102, "current_zones": []}
        )
        self.assert_verdict(result, "occupied", 1, reason="inside")

    def test_end_time_advances_order_even_when_frame_time_is_unchanged(self):
        self.send("new")
        self.send("update", at=101)
        result = self.send("end", at=101, now=102, end_time=102)
        self.assert_verdict(result, "holding", 1, reason="track_ended")
        self.assert_verdict(
            self.send("update", at=101.5, now=102.1),
            "holding",
            1,
            reason="event_out_of_order",
        )
        self.assert_verdict(
            self.send("new", at=103), "holding", 1, reason="event_out_of_order"
        )
        self.assert_verdict(self.engine.tick(106), "clear", 0, reason="holding_expired")

    def test_same_frame_end_without_end_time_still_closes(self):
        self.send("new")
        self.send("update", at=101)
        self.assert_verdict(
            self.send("end", at=101, end_time=None), "holding", 1, reason="track_ended"
        )

    def test_an_end_reporting_outside_is_an_explicit_exit(self):
        self.send("new")
        self.assert_verdict(
            self.send("end", at=101, inside=False), "clear", 0, reason="exited"
        )
        self.assert_verdict(
            self.send("new", "sample-b", at=102), "occupied", 1, True, "entered"
        )

    def test_end_for_untracked_id_cannot_establish_occupancy(self):
        self.assert_verdict(
            self.send("end"), "unknown", 0, reason="event_untracked_end"
        )
        self.assert_verdict(
            self.send("new", now=101), "unknown", 0, reason="event_out_of_order"
        )

    def test_close_new_id_continues_one_hold(self):
        self.send("new")
        self.assert_verdict(
            self.send("end", at=101), "holding", 1, reason="track_ended"
        )
        result = self.send("new", "sample-b", at=102, box=[12, 9, 42, 69])
        self.assert_verdict(result, "occupied", 1, reason="rejoined")
        self.assert_verdict(
            self.send("new", "sample-c", at=103), "occupied", 2, True, "entered"
        )

    def test_remote_new_id_counts_separately_from_hold(self):
        self.send("new")
        self.send("end", at=101)
        result = self.send("new", "sample-b", at=102, box=FAR)
        self.assert_verdict(result, "occupied", 2, True, "entered")
        self.assert_verdict(
            self.engine.tick(105), "occupied", 1, reason="holding_expired"
        )

    def test_new_event_disclosing_an_overlapping_start_cannot_consume_a_hold(self):
        self.send("new")
        self.send("end", at=101)
        result = self.send("new", "sample-b", at=102, start_time=100.5)
        self.assert_verdict(result, "occupied", 2, True, "entered")

    def test_other_person_already_in_zone_causes_ambiguity_if_overlapping(self):
        self.send("new")
        self.assert_verdict(
            self.send("new", "sample-b", at=100.5), "occupied", 2, True, "entered"
        )
        self.send("end", at=101)
        result = self.send("new", "sample-c", at=102)
        self.assert_verdict(result, "occupied", 3, True, "entered_ambiguous")

    def test_two_matching_pending_tracks_do_not_get_merged(self):
        self.send("new")
        self.send("new", "sample-b", at=100.5)
        self.send("end", at=101)
        self.send("end", "sample-b", at=101.5)
        result = self.send("new", "sample-c", at=102)
        self.assert_verdict(result, "occupied", 3, True, "entered_ambiguous")

    def test_unknown_or_invalid_geometry_preserves_alert(self):
        for box in (None, [], [1, 1, 1, 2], [True, 0, 2, 3], [1, 2, float("inf"), 3]):
            with self.subTest(box=box):
                self.engine = Engine(Settings(CAMERA, ZONE))
                self.send("new")
                self.send("end", at=101)
                result = self.send("new", "sample-b", at=102, box=box)
                self.assert_verdict(result, "occupied", 2, True, "entered_no_box")

    def test_matching_requires_source_and_receipt_time_windows(self):
        self.send("new")
        self.send("end", at=101, now=105)
        self.assert_verdict(
            self.send("new", "sample-b", at=106), "occupied", 2, True, "entered"
        )
        self.engine = Engine(Settings(CAMERA, ZONE))
        self.send("new")
        self.send("end", at=101)
        self.assert_verdict(
            self.send("new", "sample-b", at=104, now=105),
            "occupied",
            1,
            True,
            "entered",
        )

    def test_existing_track_enters_independently_of_nearby_hold(self):
        self.send("new")
        self.send("new", "sample-b", at=100.5, inside=False)
        self.send("end", at=101)
        result = self.send("update", "sample-b", at=102)
        self.assert_verdict(result, "occupied", 2, True, "entered")

    def test_zero_grace_clears_when_last_track_ends(self):
        self.engine = Engine(Settings(CAMERA, ZONE, grace=0))
        self.send("new")
        self.assert_verdict(self.send("end", at=101), "clear", 0, reason="exited")

    def test_repeated_and_delayed_messages_do_not_change_state(self):
        self.send("new", at=101)
        self.assert_verdict(
            self.send("new", at=101, now=102),
            "occupied",
            1,
            reason="event_out_of_order",
        )
        self.assert_verdict(
            self.send("update", at=100, now=103, inside=False),
            "occupied",
            1,
            reason="event_out_of_order",
        )
        self.assert_verdict(
            self.send("update", at=102, now=104, inside=False),
            "clear",
            0,
            reason="exited",
        )

    def test_delayed_aged_future_and_retained_inputs(self):
        self.assert_verdict(
            self.send("new", at=84, now=100), "unknown", 0, reason="event_old"
        )
        self.assert_verdict(
            self.send("new", at=103, now=100), "unknown", 0, reason="event_future"
        )
        result = self.engine.feed("events", event("new"), 100, retained=True)
        self.assert_verdict(result, "unknown", 0, reason="event_retained")
        self.assert_verdict(
            self.send("new", at=85, now=100), "occupied", 1, True, "entered"
        )

    def test_other_camera_label_and_false_positive_do_not_establish_evidence(self):
        for fields in ({"camera": "other"}, {"label": "cat"}, {"false_positive": True}):
            with self.subTest(fields=fields):
                self.assert_verdict(
                    self.send("new", **fields), "unknown", 0, reason="event_irrelevant"
                )

    def test_bad_shapes_nonnumeric_time_and_oversized_payload_are_ignored(self):
        malformed = [
            b"\xff",
            "{" * 5000,
            "x" * (256 * 1024 + 1),
            [],
            None,
            {"type": [], "after": {}},
            {"type": "new", "after": []},
            event("new", current_zones=[{}]),
            event("new", current_zones=[ZONE] * 65),
            event("new", frame_time=True),
            event("new", frame_time=float("nan")),
            event("new", frame_time=10**300),
            event("new", frame_time="100"),
            event("end", end_time=float("inf")),
            event("new", id="x" * 257),
        ]
        for item in malformed:
            with self.subTest(item=type(item)):
                result = self.engine.feed("events", item, 100)
                self.assert_verdict(result, "unknown", 0, reason="event_invalid")

    def test_first_health_online_preserves_a_fresh_observation(self):
        self.send("new")
        result = self.engine.feed("broker", b"online", 101)
        self.assert_verdict(result, "occupied", 1)
        self.assertTrue(result.broker)
        self.assertIsNone(result.available)

    def test_status_channels_gate_events_and_recovery_watermark(self):
        self.send("new")
        result = self.engine.feed("available", b"stopped", 101, retained=True)
        self.assert_verdict(result, "unknown", 0, reason="frigate_offline")
        self.assertFalse(result.available)
        self.engine.feed("detect", "offline", 101.5)
        self.engine.feed("broker", "offline", 102)
        self.assert_verdict(
            self.send("new", "sample-b", at=103), "unknown", 0, reason="broker_offline"
        )
        self.assertEqual(
            self.engine.feed("broker", "online", 104).reason, "frigate_offline"
        )
        self.assertEqual(
            self.engine.feed("available", "online", 105).reason, "detect_offline"
        )
        self.assert_verdict(
            self.engine.feed("detect", "online", 106),
            "unknown",
            0,
            reason="awaiting_event",
        )
        self.assert_verdict(
            self.send("new", "sample-b", at=106, now=107),
            "unknown",
            0,
            reason="event_before_reset",
        )
        current = self.send("update", at=108, before={"current_zones": [ZONE]})
        self.assert_verdict(current, "occupied", 1, reason="inside")

    def test_unrelated_messages_and_online_levels_do_not_extend_staleness(self):
        self.engine = Engine(Settings(CAMERA, ZONE, stale=10))
        self.send("new")
        self.engine.feed("available", "online", 108)
        self.send("new", "other-track", at=109, camera="other")
        self.assert_verdict(self.engine.tick(110), "unknown", 0, reason="stale")
        self.assert_verdict(
            self.send("update", at=109, now=111),
            "unknown",
            0,
            reason="event_before_reset",
        )
        self.assert_verdict(self.send("update", at=111), "occupied", 1, reason="inside")

    def test_old_entry_evidence_after_reconnect_restores_presence_without_alert(self):
        self.engine.feed("broker", "offline", 100)
        self.engine.feed("broker", "online", 101)
        result = self.send(
            "update", at=102, before={"frame_time": 99, "current_zones": []}
        )
        self.assert_verdict(result, "occupied", 1, reason="inside")
        result = self.send("new", "sample-b", at=103, start_time=100)
        self.assert_verdict(result, "occupied", 2, reason="inside")
        result = self.send(
            "update",
            "sample-c",
            at=104,
            before={"frame_time": 103, "current_zones": []},
        )
        self.assert_verdict(result, "occupied", 3, True, "entered")

    def test_other_tracks_do_not_extend_an_inside_tracks_staleness(self):
        self.engine = Engine(Settings(CAMERA, ZONE, stale=10))
        self.send("new")
        self.send("new", "sample-b", at=105)
        self.send("update", "sample-b", at=109)
        self.assert_verdict(self.engine.tick(110), "occupied", 1, reason="track_stale")
        self.assert_verdict(
            self.send("update", at=109, now=110),
            "occupied",
            1,
            reason="event_out_of_order",
        )
        self.assert_verdict(
            self.send("update", "sample-b", at=111, inside=False),
            "clear",
            0,
            reason="exited",
        )

    def test_fresh_event_after_idle_gap_can_reestablish_state_on_receipt(self):
        self.engine = Engine(Settings(CAMERA, ZONE, stale=10))
        self.send("new")
        result = self.send("new", "sample-b", at=110.5, now=111, inside=False)
        self.assert_verdict(result, "clear", 0, reason="outside")

    def test_impossible_clock_values_and_unknown_kinds_are_safe(self):
        self.send("new")
        for now in (99, True, float("nan"), float("inf"), "100"):
            with self.subTest(now=now):
                self.assert_verdict(
                    self.engine.tick(now), "occupied", 1, reason="invalid_clock"
                )
        self.assert_verdict(
            self.engine.feed([], "", 101), "occupied", 1, reason="unsupported_kind"
        )
        self.assert_verdict(
            self.engine.feed("detect", ["online"], 102),
            "occupied",
            1,
            reason="status_invalid",
        )

    def test_track_capacity_fails_closed_and_recovers_after_history_expires(self):
        for number in range(512):
            result = self.send("new", f"synthetic-{number}")
        self.assert_verdict(result, "occupied", 512, True)
        self.assert_verdict(
            self.send("new", "synthetic-overflow"),
            "unknown",
            0,
            reason="capacity_exceeded",
        )
        result = self.send("new", "synthetic-new", at=116)
        self.assert_verdict(result, "occupied", 1, True, "entered")

    def test_configuration_ranges_reject_invalid_numbers(self):
        for fields in (
            {"grace": -1},
            {"grace": 31},
            {"stale": 9},
            {"stale": 3601},
            {"max_age": 0},
            {"max_age": 121},
            {"max_age": True},
            {"stale": float("nan")},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                Settings(CAMERA, ZONE, **fields)


if __name__ == "__main__":
    unittest.main()
