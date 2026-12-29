"""Static metadata, privacy boundaries and release layout."""

import ast
import io
import json
import re
import struct
import sys
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from package_release import INTEGRATION, RUNTIME, SOURCE, archive

HOME = ROOT / INTEGRATION


def strings(item):
    if isinstance(item, dict):
        return {k: strings(v) for k, v in item.items()}
    if not isinstance(item, str) or not item.strip():
        raise AssertionError("Expected nonempty translated text")
    return re.findall(r"\{[a-z_]+\}", item)


class MetadataTests(unittest.TestCase):
    def test_manifest_and_marketplace_layout(self):
        manifest = json.loads((HOME / "manifest.json").read_bytes())
        hacs = json.loads((ROOT / "hacs.json").read_bytes())
        self.assertEqual(manifest["domain"], HOME.name)
        self.assertEqual(manifest["name"], hacs["name"])
        self.assertEqual(manifest["iot_class"], "local_push")
        self.assertTrue(manifest["config_flow"])
        self.assertEqual(manifest["requirements"], [])
        self.assertEqual(manifest["dependencies"], ["mqtt"])
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(hacs["homeassistant"], r"^\d{4}\.\d{1,2}\.\d+$")
        self.assertEqual(
            (HOME / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes()
        )
        for name in ("README.md", "README_zh.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("zone-relay-" + manifest["version"] + ".zip", text)
            self.assertIn("zone_relay_entry", text)
            self.assertIn("2026.12.0", text)
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if not target.startswith("https://"):
                    self.assertTrue((ROOT / target).is_file(), target)

    def test_translations_match_config_and_entities(self):
        base = json.loads((HOME / "strings.json").read_bytes())
        self.assertEqual(base, json.loads((HOME / "translations/en.json").read_bytes()))
        zh = json.loads((HOME / "translations/zh-Hans.json").read_bytes())
        self.assertEqual(strings(base), strings(zh))
        self.assertEqual(set(base["entity"]), {"binary_sensor", "event"})
        self.assertEqual(
            set(base["config"]["step"]["user"]["data"]), {"camera", "zone", "prefix"}
        )
        self.assertEqual(
            set(base["options"]["step"]["init"]["data"]), {"grace", "max_age", "stale"}
        )

    def test_icons_use_requested_dimensions_without_text_or_exif(self):
        for name, size in (("icon.png", 256), ("icon@2x.png", 512)):
            content = (HOME / "brand" / name).read_bytes()
            self.assertEqual(content[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", content[16:24]), (size, size))
            offset = 8
            while offset < len(content):
                length = struct.unpack(">I", content[offset : offset + 4])[0]
                self.assertNotIn(
                    content[offset + 4 : offset + 8],
                    (b"eXIf", b"tEXt", b"iTXt", b"zTXt"),
                )
                offset += 12 + length
            self.assertEqual(offset, len(content))

    def test_no_external_client_or_payload_logger_in_integration(self):
        # Keep transport inside the built-in HA MQTT integration.
        for path in HOME.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("async_publish(", text)
            self.assertNotIn("_LOGGER", text)
            # The runtime uses Python 3.12+ type aliases, so inspect imports as text.
            imports = re.findall(
                r"^\s*(?:from|import)\s+(\w+)", text, flags=re.MULTILINE
            )
            extra = (
                set(imports) - sys.stdlib_module_names - {"homeassistant", "probatio"}
            )
            self.assertFalse(extra, (path.name, extra))
        tree = ast.parse((HOME / "engine.py").read_text(encoding="utf-8"))
        imported = {
            a.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for a in node.names
        }
        self.assertEqual(imported, {"json"})

    def test_install_allowlist_and_stable_archive(self):
        self.assertTrue(all((ROOT / p).is_file() for p in SOURCE))
        self.assertLess(RUNTIME, SOURCE)
        self.assertTrue(all(p.startswith(INTEGRATION) for p in RUNTIME))
        self.assertFalse(
            any(".." in Path(p).parts or Path(p).is_absolute() for p in SOURCE)
        )
        files = {p: (ROOT / p).read_bytes() for p in RUNTIME}
        first = archive(files)
        self.assertEqual(first, archive(dict(reversed(list(files.items())))))
        with ZipFile(io.BytesIO(first)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.namelist(), sorted(RUNTIME))
            for path in z.namelist():
                self.assertEqual(files[path], z.read(path))


if __name__ == "__main__":
    unittest.main()
