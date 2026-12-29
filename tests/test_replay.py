"""Check scripted outcomes, counterexamples, UI data and exported packet shapes."""

import csv
import json
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import replay


class ReplayTests(unittest.TestCase):
    def test_first_packet_matches_readable_example(self):
        example = json.loads(
            (ROOT / "examples" / "entry.json").read_text(encoding="utf-8")
        )
        self.assertEqual(self.cases["split"]["packets"][1]["payload"], example)

    @classmethod
    def setUpClass(cls):
        cls.data = replay.report()
        cls.cases = {c["key"]: c for c in cls.data["cases"]}

    def rows(self, key, grace=4):
        return self.cases[key]["runs"][str(grace)]["rows"]

    def test_identical_observations_different_visitors(self):
        one = self.cases["split"]
        two = self.cases["lookalike"]
        self.assertNotEqual(one["truth"], two["truth"])
        self.assertEqual(one["packets"], two["packets"])
        for grace in replay.GRACES:
            for a, b in zip(
                self.rows("split", grace), self.rows("lookalike", grace), strict=True
            ):
                self.assertEqual(a["signals"], b["signals"])
                self.assertEqual(a["state"], b["state"])
        self.assertEqual(one["runs"]["4"]["scores"]["relay"]["missed"], 0)
        self.assertEqual(two["runs"]["4"]["scores"]["relay"]["missed"], 1)
        self.assertEqual(one["runs"]["0"]["scores"]["relay"]["duplicate"], 1)
        self.assertEqual(two["runs"]["0"]["scores"]["relay"]["missed"], 0)

    def test_golden_alert_times(self):
        expected = {
            "split": [1],
            "pair": [1, 3],
            "apart": [1, 4],
            "return": [1, 5],
            "replay": [2],
            "disconnect": [1],
            "expiry": [1],
            "lookalike": [1],
            "no_box": [1, 3],
        }
        self.assertEqual(set(self.cases), set(expected))
        for key, want in expected.items():
            actual = [r["t"] for r in self.rows(key) if r["signals"]["relay"]]
            self.assertEqual(actual, want, key)

    def test_silence_and_disconnect_are_visible(self):
        self.assertEqual(
            [r["state"] for r in self.rows("disconnect")],
            [
                "unknown",
                "occupied",
                "unavailable",
                "unknown",
                "unknown",
                "occupied",
                "clear",
            ],
        )
        self.assertEqual(
            [r["state"] for r in self.rows("expiry")],
            ["unknown", "occupied", "holding", "holding", "clear", "clear", "unknown"],
        )
        self.assertEqual(self.rows("pair")[3]["count"], 2)
        self.assertEqual(self.rows("apart")[3]["count"], 2)
        self.assertEqual(self.rows("apart")[3]["state"], "occupied")

    def test_controls_share_inputs_not_truth(self):
        for fixture in replay.fixtures():
            stripped = {
                "steps": [
                    {k: v for k, v in step.items() if k not in {"gap", "visit"}}
                    for step in fixture["steps"]
                ]
            }
            self.assertEqual(replay.expand(stripped), replay.expand(fixture))
            for packet in replay.expand(fixture):
                for key in ("truth", "visit", "gap", "boundary"):
                    self.assertNotIn(f'"{key}"', json.dumps(packet))
        for name in ("track", "quiet", "review"):
            for case in self.cases.values():
                scores = [r["scores"][name] for r in case["runs"].values()]
                self.assertTrue(all(s == scores[0] for s in scores))

    def test_report_totals_and_limits(self):
        for group in self.data["summary"].values():
            for totals in group.values():
                for s in totals["scores"].values():
                    self.assertEqual(s["visits"], s["hits"] + s["missed"])
                    self.assertEqual(
                        s["alerts"], s["hits"] + s["duplicate"] + s["unmatched"]
                    )
                self.assertEqual(totals["false_clear"], 0)
        all_cases = self.data["summary"]["all"]["4"]
        self.assertEqual(all_cases["gap_samples"], 4)
        self.assertEqual(
            all_cases["scores"]["relay"],
            {
                "visits": 13,
                "hits": 12,
                "alerts": 13,
                "duplicate": 1,
                "missed": 1,
                "unmatched": 0,
                "median_ms": 200,
                "max_ms": 200,
            },
        )
        core = self.data["summary"]["standard"]["4"]["scores"]
        self.assertEqual(core["relay"]["hits"], 10)
        self.assertEqual(core["relay"]["duplicate"], 0)
        self.assertEqual(core["track"]["duplicate"], 1)
        self.assertEqual(core["review"]["missed"], 3)
        self.assertEqual(core["quiet"]["missed"], 3)

    def test_each_drawn_track_has_corresponding_evidence(self):
        for case in self.cases.values():
            for run in case["runs"].values():
                for row in run["rows"]:
                    self.assertEqual(len(row["tracks"]), row["count"], row)
                    self.assertTrue(
                        all(
                            t.get("until", row["t"] + 1) > row["t"]
                            for t in row["tracks"]
                        )
                    )

    def test_metrics_can_detect_unmatched_alerts(self):
        bogus = {"t": 2, "signals": {"relay": True}}
        result = replay.metrics([bogus], {"v1": 0.8}, "relay")
        self.assertEqual(result["unmatched"], 1)
        self.assertEqual(result["missed"], 1)
        self.assertEqual(result["hits"], 0)

    def test_export_is_deterministic_and_self_contained(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)

            def digests():
                return {p.name: sha256(p.read_bytes()).digest() for p in path.iterdir()}

            replay.write_outputs(self.data, path, "zh")
            first = digests()
            self.assertEqual(set(first), {"index.html", "events.csv", "report.json"})
            replay.write_outputs(replay.report(), path, "zh")
            self.assertEqual(first, digests())
            self.assertEqual(
                json.loads((path / "report.json").read_text(encoding="utf-8")),
                self.data,
            )
            doc = (path / "index.html").read_text(encoding="utf-8")
            self.assertIn('lang="zh"', doc)
            self.assertIn("default-src 'none'", doc)
            self.assertNotIn("{{REPORT}}", doc)
            self.assertNotIn("<script src", doc)
            with (path / "events.csv").open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(
                len(rows),
                len(replay.GRACES)
                * sum(len(c["packets"]) for c in self.cases.values()),
            )
            self.assertEqual(
                sum(int(r["relay"]) for r in rows if r["grace_s"] == "4"), 13
            )

    def test_script_terminator_is_escaped(self):
        sample = {"caption": "</script><script>window.x=1</script>"}
        doc = replay.render(sample)
        self.assertNotIn(sample["caption"], doc)
        self.assertIn("\\u003c/script\\u003e", doc)


if __name__ == "__main__":
    unittest.main()
