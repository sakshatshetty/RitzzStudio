import json
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

POLISH = Path(".github/workflows/ritzz-creative-polish.yml")
RELEASE = Path(".github/workflows/ritzz-polish-sfx-release.yml")
sys.path.insert(0, str(Path("tools/video_polish/scripts").resolve()))

from scripts.build_polish_sound_effects import ARCHIVE_NAME, LIBRARY, VARIANTS, build  # noqa: E402
from scripts.prepare_polish_sound_effects import prepare  # noqa: E402


def test_polish_workflow_feeds_from_v2_run_and_never_uploads_to_youtube():
    text = POLISH.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    inputs = workflow[True]["workflow_dispatch"]["inputs"]

    assert inputs["source_run_id"]["required"] is True
    assert inputs["subtitles"]["options"] == ["auto", "on", "off"]
    assert [o[:2] for o in inputs["editorial_style"]["options"]] == ["V1", "V2", "V3", "V4"]
    assert [o[:2] for o in inputs["subtitle_style"]["options"]] == ["V1", "V2", "V3", "V4"]
    assert inputs["editorial_style"]["default"].startswith("V1")
    assert "--editorial-style" in text and "--subtitle-style" in text
    assert workflow["permissions"] == {"actions": "read", "contents": "read"}
    assert "RITZZ Creative Package Production_V2" in text
    assert "ritzz-creative-production-" in text
    assert "-checkpoint" in text
    assert "polish-sound-effects" in text
    assert "GOOGLE_" not in text
    assert "run_private_upload_stage" not in text
    assert "upload_packaged_video" not in text
    assert "secrets." not in text
    required = [
        "Validate inputs and the source run",
        "Download and restore the V2 project checkpoint",
        "Prepare sound effects",
        "Polish the video",
        "Verify the polished video",
        "Save the polished video into a new project checkpoint",
        "Upload the polished project checkpoint",
        "Upload the polished video",
    ]
    positions = [text.index(step) for step in required]
    assert positions == sorted(positions)


def test_sfx_release_workflow_is_one_time_and_refuses_to_replace():
    text = RELEASE.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)

    assert workflow["permissions"] == {"contents": "write"}
    assert "polish-sound-effects" in text
    assert "Refuse to replace an existing release" in text
    assert "gh release delete" not in text
    assert "--clobber" not in text
    assert text.index("Refuse to replace an existing release") < text.index("gh release create")


def test_delete_workflow_protects_both_sound_effects_releases():
    script = Path("delete_workflow.ps1").read_text(encoding="utf-8")

    assert "'pro-sound-effects'" in script
    assert "'polish-sound-effects'" in script
    assert "-ccontains $ProjectId" in script


def test_library_builds_valid_archive_matching_picker_keywords(tmp_path):
    import sfx

    archive = build(tmp_path)
    assert archive.name == ARCHIVE_NAME
    library = prepare(archive, tmp_path / "out")
    manifest = json.loads((library / "manifest.json").read_text(encoding="utf-8"))

    assert len(manifest["effects"]) == len(LIBRARY) * VARIANTS
    picked = sfx.library(str(library))
    for kind in LIBRARY:
        assert len(picked[kind]) == VARIANTS, kind


def test_library_archive_is_reproducible(tmp_path):
    first = build(tmp_path / "a").read_bytes()
    second = build(tmp_path / "b").read_bytes()
    assert first == second


@pytest.mark.parametrize("name", ["../evil.wav", "sub/dir.wav", "run.sh"])
def test_prepare_rejects_unsafe_archives(tmp_path, name):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("manifest.json", json.dumps({"effects": [{"file": "a.wav"}]}))
        bundle.writestr("a.wav", b"x")
        bundle.writestr(name, b"x")
    with pytest.raises(ValueError):
        prepare(archive, tmp_path / "out")


def test_approval_workflow_accepts_polish_runs_and_uploads_the_polished_checkpoint():
    approval = Path(".github/workflows/ritzz-creative-approval-upload.yml").read_text(encoding="utf-8")
    polish = POLISH.read_text(encoding="utf-8")

    assert ".github/workflows/ritzz-creative-polish.yml" in approval
    assert ".path == $polish_workflow" in approval
    assert '.event == "workflow_dispatch" and .conclusion == "success"' in approval
    # the polish run publishes the checkpoint under the exact name the approval workflow downloads
    assert "name: ritzz-creative-production-${{ steps.source.outputs.project_id }}-checkpoint" in polish
    assert "name: ritzz-creative-production-${{ inputs.project_id }}-checkpoint" in approval
    # the polished file replaces the video both packaging and upload read
    assert 'cp -- "$output" "$VIDEO"' in polish
    assert "video/ritzz_test.mp4" in polish
    assert Path("scripts/package_creative_production.py").read_text(encoding="utf-8").count('"video" / "ritzz_test.mp4"') == 1
    assert Path("scripts/run_private_upload_stage.py").read_text(encoding="utf-8").count('"video" / "ritzz_test.mp4"') == 1



def test_polish_encodes_in_the_upload_bitrate_range():
    text = POLISH.read_text(encoding="utf-8")
    assert "--target-mbps 10" in text and "8_000_000 <= rate <= 12_000_000" in text
