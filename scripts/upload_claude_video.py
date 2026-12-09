"""Upload a Flow-ready text and MP4 pair from a downloaded GitHub release."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.project.packaging import youtube_tag_character_count
from modules.publishing.youtube_provider import YouTubeProvider

_SECTION_PATTERN = re.compile(
    r"^\s*#\s*(Project ID|Title|Word|Expected minutes|Script|Description|"
    r"Tags|Sources|Storyboard|Category ID|Made for kids|Notify subscribers)\s*$",
    re.IGNORECASE,
)
_BOOLEAN_VALUES = {"true": True, "false": False}


def parse_flow_ready_metadata(text_file: str | Path) -> dict[str, Any]:
    path = Path(text_file)
    text = path.read_text(encoding="utf-8-sig")
    sections: dict[str, list[str]] = {}
    current: str | None = None

    for line in text.splitlines():
        match = _SECTION_PATTERN.match(line)
        if match:
            current = match.group(1).casefold()
            if current in sections:
                raise ValueError(f"The Flow-ready text repeats the '#{match.group(1)}' section.")
            sections[current] = []
            continue
        if current is not None:
            sections[current].append(line)

    def required(name: str) -> str:
        value = "\n".join(sections.get(name.casefold(), [])).strip()
        if not value:
            raise ValueError(f"The Flow-ready text is missing a non-empty '#{name}' section.")
        return value

    title = required("Title")
    description = required("Description")
    tags = [line.strip() for line in sections.get("tags", []) if line.strip()]

    if len(title) > 100:
        raise ValueError("The YouTube title exceeds 100 characters.")
    if len(description) > 5000:
        raise ValueError("The YouTube description exceeds 5000 characters.")
    if not tags:
        raise ValueError("The Flow-ready text must include at least one tag under '#Tags'.")
    if youtube_tag_character_count(tags) > 500:
        raise ValueError("YouTube tags exceed the 500-character encoded limit.")

    category_id = "\n".join(sections.get("category id", [])).strip() or "27"
    if not re.fullmatch(r"\d{1,3}", category_id):
        raise ValueError("'#Category ID' must contain a numeric YouTube category ID.")

    def optional_boolean(name: str, default: bool) -> bool:
        value = "\n".join(sections.get(name.casefold(), [])).strip().casefold()
        if not value:
            return default
        if value not in _BOOLEAN_VALUES:
            raise ValueError(f"'#{name}' must be 'true' or 'false'.")
        return _BOOLEAN_VALUES[value]

    return {
        "project_id": "\n".join(sections.get("project id", [])).strip(),
        "title": title,
        "description": description,
        "metadata": {
            "category_id": category_id,
            "tags": tags,
            "privacy_status": "private",
            "made_for_kids": optional_boolean("Made for kids", False),
            "notify_subscribers": optional_boolean("Notify subscribers", True),
        },
    }


def find_release_inputs(input_directory: str | Path) -> tuple[Path, Path]:
    directory = Path(input_directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"Release input directory does not exist: {directory}")

    text_files = sorted(path for path in directory.iterdir() if path.is_file() and path.suffix.casefold() == ".txt")
    video_files = sorted(path for path in directory.iterdir() if path.is_file() and path.suffix.casefold() == ".mp4")
    if len(text_files) != 1:
        raise ValueError(f"Expected exactly one .txt release asset; found {len(text_files)}.")
    if len(video_files) != 1:
        raise ValueError(f"Expected exactly one .mp4 release asset; found {len(video_files)}.")
    if text_files[0].stat().st_size == 0 or video_files[0].stat().st_size == 0:
        raise ValueError("The Flow-ready text and MP4 release assets must not be empty.")
    return text_files[0], video_files[0]


def find_thumbnail(input_directory: str | Path) -> Path | None:
    directory = Path(input_directory)
    for name in ("Thumbnail.png", "Thumbnail.jpg", "thumbnail.png", "thumbnail.jpg"):
        candidate = directory / name
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    return None


def upload_release_video(
    *,
    text_file: str | Path,
    video_file: str | Path,
    provider: YouTubeProvider,
    expected_channel_title: str,
    thumbnail_file: str | Path | None = None,
) -> dict[str, Any]:
    package = parse_flow_ready_metadata(text_file)
    channel = provider.verify_authenticated_channel(expected_channel_title)
    result = provider.upload_video(
        video_file=video_file,
        title=package["title"],
        description=package["description"],
        metadata=package["metadata"],
    )
    thumbnail_status = "not provided"
    if thumbnail_file is not None:
        try:
            provider.set_thumbnail(video_id=result["video_id"], thumbnail_file=thumbnail_file)
            thumbnail_status = "set"
        except Exception as exc:  # the video is already uploaded; do not fail the run
            thumbnail_status = f"FAILED ({exc}); set it manually in YouTube Studio"
            print(f"WARNING: thumbnail {thumbnail_status}", file=sys.stderr)
    return {
        "project_id": package["project_id"],
        "title": package["title"],
        "thumbnail": thumbnail_status,
        "video_id": result["video_id"],
        "url": result["url"],
        "privacy_status": "private",
        "youtube_channel": channel,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-directory", required=True)
    args = parser.parse_args()

    text_file, video_file = find_release_inputs(args.input_directory)
    credentials_file = os.environ.get("GOOGLE_CLIENT_SECRETS_FILE", "")
    token_file = os.environ.get("GOOGLE_TOKEN_FILE", "")
    channel_title = os.environ.get("RITZZ_YOUTUBE_CHANNEL_TITLE", "")
    if not credentials_file or not token_file:
        raise RuntimeError("YouTube OAuth credential and token file paths are required.")
    provider = YouTubeProvider(credentials_file, token_file)
    result = upload_release_video(
        text_file=text_file,
        video_file=video_file,
        provider=provider,
        expected_channel_title=channel_title,
        thumbnail_file=find_thumbnail(args.input_directory),
    )
    print(json.dumps(result, indent=2))

    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with Path(summary_file).open("a", encoding="utf-8") as summary:
            summary.write(
                "## Claude video upload\n\n"
                f"- Title: {result['title']}\n"
                f"- YouTube: {result['url']}\n"
                f"- Channel: {result['youtube_channel']['channel_title']}\n"
                f"- Thumbnail: {result['thumbnail']}\n"
                "- Visibility: private\n"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
