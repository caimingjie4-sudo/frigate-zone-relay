"""Build reproducible local release files from a clean Git checkout."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = "custom_components/zone_relay/"
RUNTIME = {
    INTEGRATION + p
    for p in (
        "LICENSE",
        "__init__.py",
        "binary_sensor.py",
        "brand/icon.png",
        "brand/icon@2x.png",
        "config_flow.py",
        "const.py",
        "diagnostics.py",
        "engine.py",
        "entity.py",
        "event.py",
        "icons.json",
        "manifest.json",
        "runtime.py",
        "strings.json",
        "translations/en.json",
        "translations/zh-Hans.json",
    )
}
SOURCE = RUNTIME | {
    ".gitattributes",
    ".github/workflows/hacs.yaml",
    ".github/workflows/hassfest.yaml",
    ".gitignore",
    "LICENSE",
    "README.md",
    "README_zh.md",
    "hacs.json",
    "docs/engine.md",
    "docs/replay-en.png",
    "docs/replay-zh.png",
    "docs/validation.md",
    "docs/validation_zh.md",
    "examples/entry.json",
    "examples/scenarios.json",
    "src/icon.svg",
    "src/replay.py",
    "src/report.css",
    "src/report.html",
    "src/report.js",
    "src/package_release.py",
    "tests/ha_smoke.py",
    "tests/test_engine.py",
    "tests/test_replay.py",
    "tests/test_metadata.py",
}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def tree() -> dict[str, bytes]:
    if Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != ROOT:
        raise SystemExit("Run from the integration repository")
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise SystemExit("A clean checkout is required")
    names = {
        n.decode()
        for n in git("ls-tree", "-r", "-z", "--name-only", "HEAD").split(b"\0")
        if n
    }
    if names != SOURCE:
        raise SystemExit("Review and update the release file list before packaging")
    files = {}
    for name in sorted(SOURCE):
        path = ROOT / name
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(ROOT)
        ):
            raise SystemExit("Expected a regular source file")
        contents = git("show", "HEAD:" + name)
        if path.read_bytes() != contents:
            raise SystemExit(f"Working file differs from the Git object: {name}")
        files[name] = contents
    return files


def archive(files: dict[str, bytes], prefix: str = "") -> bytes:
    """Stable permissions, order, bytes and time across systems."""
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as z:
        for name in sorted(files):
            item = ZipInfo(prefix + name, date_time=(2026, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            z.writestr(item, files[name])
    return stream.getvalue()


def build() -> None:
    files = tree()
    version = json.loads(files[INTEGRATION + "manifest.json"])["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit("Expected a three-part version")
    if files["LICENSE"] != files[INTEGRATION + "LICENSE"]:
        raise SystemExit("The two license texts must match")
    sys.path.insert(0, str(ROOT / "src"))
    import replay

    name = f"zone-relay-{version}"
    assets = {
        f"{name}.zip": archive({p: files[p] for p in RUNTIME}),
        f"{name}-source.zip": archive(files, prefix=name + "/"),
        f"{name}-replay.html": replay.render(replay.report()).encode("utf-8"),
    }
    sums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {key}\n"
        for key, data in sorted(assets.items())
    )
    assets["SHA256SUMS"] = sums.encode("ascii")
    dest = ROOT / "dist"
    if dest.is_symlink() or dest.resolve().parent != ROOT:
        raise SystemExit("Choose a local dist directory")
    dest.mkdir(exist_ok=True)
    for file, body in assets.items():
        path = dest / file
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise SystemExit("Expected an ordinary output file")
        if path.exists() and path.read_bytes() != body:
            raise SystemExit(f"Different build already exists at dist/{file}")
    for file, body in assets.items():
        path = dest / file
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(body)
    print(git("rev-parse", "HEAD").decode().strip())
    print(sums, end="")


if __name__ == "__main__":
    build()
