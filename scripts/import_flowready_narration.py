"""Create a narration-only project from a Flow-ready text file (no images or storyboard needed).

The project has the same layout the creative-package import creates (script/script.json and
production_config.json), so scripts/run_voice_stage.py can generate and align the narration unchanged.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.project.config import ProductionConfig
from modules.project.manager import ProjectManager
from modules.script.models import Script, ScriptSection

_SECTION = re.compile(
    r"^\s*#\s*(Project ID|Title|Word|Expected minutes|Script|Description|Tags|Sources|Storyboard)\s*$",
    re.IGNORECASE,
)
_PROJECT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
WORDS_PER_MINUTE = 170
MAX_SENTENCE_WORDS = None  # upper sentence-length limit disabled for now (was 15)


def parse_flow_ready(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        match = _SECTION.match(line)
        if match:
            current = match.group(1).lower()
            if current in sections:
                raise ValueError(f"The Flow-ready text repeats the '#{match.group(1)}' section.")
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    joined = {name: "\n".join(lines).strip() for name, lines in sections.items()}
    if joined.get("title"):
        # The master prompt puts "First 60s payoff: ..." on the line after the title,
        # inside the #Title section. Keep only the title line.
        title_lines = [
            line.strip()
            for line in joined["title"].splitlines()
            if line.strip() and not re.match(r"^first\s+60s\s+payoff\s*:", line.strip(), re.IGNORECASE)
        ]
        joined["title"] = title_lines[0] if title_lines else ""
    for required in ("project id", "title", "word", "expected minutes", "script"):
        if not joined.get(required):
            raise ValueError(f"The Flow-ready text is missing a non-empty '#{required}' section.")
    return joined


def build_project(flow_ready: Path, projects_directory: Path) -> str:
    sections = parse_flow_ready(flow_ready.read_text(encoding="utf-8"))
    project_id = sections["project id"]
    if not _PROJECT_ID.fullmatch(project_id):
        raise ValueError("#Project ID must be 1-80 letters, numbers, underscores or hyphens.")
    if not re.fullmatch(r"\d+", sections["word"]) or not re.fullmatch(r"\d+", sections["expected minutes"]):
        raise ValueError("'#Word' and '#expected minutes' must be whole numbers.")
    minutes = int(sections["expected minutes"])
    if minutes < 1:
        raise ValueError("'#expected minutes' must be at least 1.")
    script_text = sections["script"]
    word_count = len(script_text.split())
    if word_count != int(sections["word"]):
        raise ValueError(f"Word count mismatch: header says {sections['word']}; script has {word_count}.")
    seconds = minutes * 60
    minimum_words = math.ceil(seconds * WORDS_PER_MINUTE / 60)
    if word_count < minimum_words:
        raise ValueError(
            f"Script estimates to {word_count * 60 / WORDS_PER_MINUTE:.0f}s at {WORDS_PER_MINUTE} wpm; "
            f"target is at least {seconds}s ({minimum_words} words)."
        )
    for index, sentence in enumerate(re.split(r"(?<=[.!?])\s+", script_text), start=1):
        if MAX_SENTENCE_WORDS is not None and len(sentence.split()) > MAX_SENTENCE_WORDS:
            raise ValueError(f"Sentence {index} has {len(sentence.split())} words; maximum is {MAX_SENTENCE_WORDS}.")

    manager = ProjectManager(projects_directory)
    try:
        project = manager.load_project(project_id)
    except FileNotFoundError:
        project = manager.create_project(sections["title"], project_id=project_id)
    directory = manager.get_project_path(project)
    first_sentence = re.split(r"(?<=[.!?])\s+", script_text.strip(), maxsplit=1)[0]
    script = Script(
        topic=sections["title"],
        target_duration_seconds=seconds,
        target_word_count=min(max(1, word_count), 2000),
        hook=first_sentence or script_text[:200],
        sections=[
            ScriptSection(
                section_id="supplied_script",
                section_type="explanation",
                title="Supplied narration",
                narration=script_text,
                estimated_seconds=min(180, max(10, seconds)),
            )
        ],
        total_estimated_seconds=seconds,
        total_word_count=word_count,
        closing_message=script_text.strip().splitlines()[-1],
        user_supplied=True,
    )
    (directory / "script").mkdir(parents=True, exist_ok=True)
    (directory / "script" / "script.json").write_text(script.model_dump_json(indent=2) + "\n", encoding="utf-8")
    config = ProductionConfig(
        target_duration_seconds=seconds,
        minimum_duration_seconds=seconds,
        words_per_minute=WORDS_PER_MINUTE,
    )
    (directory / "production_config.json").write_text(config.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return project_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow-ready", required=True)
    parser.add_argument("--projects-dir", default=os.environ.get("RITZZ_PROJECTS_DIR", "projects"))
    arguments = parser.parse_args()
    project_id = build_project(Path(arguments.flow_ready), Path(arguments.projects_dir))
    print(json.dumps({"project_id": project_id, "status": "narration_project_ready"}))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"project_id={project_id}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
