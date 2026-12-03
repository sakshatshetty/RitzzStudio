"""Generate the polish sound-effects library (royalty-free, synthesised) and package it as a release ZIP.

Run once; the ZIP is published as the permanent ``polish-sound-effects`` release. Each effect kind has several
seeded variants so the polish step can rotate them. File names carry the keywords the polish picker matches on.
"""

import argparse
import hashlib
import json
import sys
import wave
import zipfile
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = PROJECT_ROOT / "tools" / "video_polish" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import sfx  # noqa: E402

ARCHIVE_NAME = "ritzz-polish-sound-effects.zip"
VARIANTS = 8
# kind -> (file stem, tags). Stems must match the keyword patterns in tools/video_polish/scripts/sfx.py KEYS.
LIBRARY = {
    "scribble": ("pencil_scribble", ["editorial", "text", "scribble"]),
    "pop": ("pop", ["editorial", "text", "pop"]),
    "swish": ("swish_text", ["editorial", "text", "transition", "swish"]),
    "tick": ("keyboard_tick", ["editorial", "text", "tick"]),
    "ping": ("ping", ["editorial", "text", "ping"]),
    "click": ("mouse_click", ["scene-change", "click"]),
}


def _wav_bytes(samples: np.ndarray) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    import io

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sfx.SR)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


def build(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    archive = output_dir / ARCHIVE_NAME
    effects = []
    members = {}
    for kind, (stem, tags) in LIBRARY.items():
        for number in range(1, VARIANTS + 1):
            samples = sfx.KINDS[kind](number * 7 + 1)
            if not np.isfinite(samples).all() or not np.abs(samples).max() > 0:
                raise ValueError(f"Generated {kind} variant {number} is silent or invalid.")
            name = f"{stem}_{number:02d}.wav"
            members[name] = _wav_bytes(samples)
            effects.append({"file": name, "kind": kind, "tags": tags, "seed": number * 7 + 1})
    manifest = {"library": "ritzz-polish-sound-effects", "sample_rate": sfx.SR, "effects": effects}
    members["manifest.json"] = json.dumps(manifest, indent=2).encode("utf-8")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))  # fixed timestamp: reproducible archive
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, members[name])
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=".pipeline-artifacts/polish-sound-effects")
    arguments = parser.parse_args()
    archive = build(Path(arguments.output))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    print(f"Built {archive} ({archive.stat().st_size} bytes, sha256 {digest}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
