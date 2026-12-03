"""Safely extract the polish sound-effects release archive."""

import argparse
import json
import zipfile
from pathlib import Path, PurePosixPath

MAX_FILES = 128
MAX_UNPACKED_BYTES = 100 * 1024 * 1024


def prepare(archive: str | Path, output: str | Path) -> Path:
    output_path = Path(output)
    output_path.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        infos = [info for info in bundle.infolist() if not info.is_dir()]
        if not infos or len(infos) > MAX_FILES:
            raise ValueError("Polish sound-effects archive has an unsupported number of files.")
        if sum(info.file_size for info in infos) > MAX_UNPACKED_BYTES:
            raise ValueError("Polish sound-effects archive is too large when unpacked.")
        names = {info.filename for info in infos}
        if "manifest.json" not in names:
            raise ValueError("Polish sound-effects archive has no root manifest.json.")
        for info in infos:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts or len(path.parts) != 1:
                raise ValueError(f"Unsafe polish sound-effects path: {info.filename}")
            if path.suffix.lower() not in {".wav", ".json"}:
                raise ValueError(f"Unsupported polish sound-effects file: {info.filename}")
        manifest = json.loads(bundle.read("manifest.json"))
        listed = {effect["file"] for effect in manifest.get("effects", [])}
        if not listed or not listed <= names:
            raise ValueError("Polish sound-effects manifest references missing files.")
        for info in infos:
            (output_path / info.filename).write_bytes(bundle.read(info))
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--output", required=True)
    arguments = parser.parse_args()
    directory = prepare(arguments.archive, arguments.output)
    print(f"Prepared polish sound-effects library at {directory}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
