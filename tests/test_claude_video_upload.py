from pathlib import Path

import pytest

from modules.publishing.youtube_provider import YouTubeProvider
from scripts.upload_claude_video import (
    find_release_inputs,
    parse_flow_ready_metadata,
    upload_release_video,
)


def _write_text(path: Path, tags: str = "history\npirates") -> Path:
    path.write_text(
        f"""# Project ID
claude-pirate-video
# Title
Why Pirates Wore Eye Patches
# Description
A short video about pirate eye patches.
# Tags
{tags}
# Category ID
27
# Made for kids
false
""",
        encoding="utf-8",
    )
    return path


def test_parse_flow_ready_metadata_reads_upload_fields_and_keeps_upload_private(tmp_path):
    text_file = _write_text(tmp_path / "Flow_Ready.txt")

    result = parse_flow_ready_metadata(text_file)

    assert result["project_id"] == "claude-pirate-video"
    assert result["title"] == "Why Pirates Wore Eye Patches"
    assert result["description"] == "A short video about pirate eye patches."
    assert result["metadata"] == {
        "category_id": "27",
        "tags": ["history", "pirates"],
        "privacy_status": "private",
        "made_for_kids": False,
        "notify_subscribers": True,
    }


def test_find_release_inputs_requires_exactly_one_text_and_mp4(tmp_path):
    _write_text(tmp_path / "brief.txt")
    (tmp_path / "video.mp4").write_bytes(b"mp4")

    assert find_release_inputs(tmp_path) == (
        tmp_path / "brief.txt",
        tmp_path / "video.mp4",
    )

    (tmp_path / "extra.mp4").write_bytes(b"mp4")
    with pytest.raises(ValueError, match="exactly one .mp4"):
        find_release_inputs(tmp_path)


def test_parse_flow_ready_metadata_rejects_missing_fields_and_oversized_tags(tmp_path):
    text_file = tmp_path / "brief.txt"
    text_file.write_text("# Title\nTitle only\n# Tags\nhistory\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Description"):
        parse_flow_ready_metadata(text_file)

    _write_text(text_file, "x" * 501)
    with pytest.raises(ValueError, match="500-character"):
        parse_flow_ready_metadata(text_file)


def test_upload_release_video_checks_channel_then_uploads_private(tmp_path):
    text_file = _write_text(tmp_path / "Flow_Ready.txt")
    video_file = tmp_path / "Video.mp4"
    video_file.write_bytes(b"mp4")

    class FakeProvider:
        def verify_authenticated_channel(self, expected_title):
            assert expected_title == "Ritzz"
            return {"channel_title": "Ritzz", "channel_id": "channel-1"}

        def upload_video(self, **kwargs):
            assert kwargs["video_file"] == video_file
            assert kwargs["title"] == "Why Pirates Wore Eye Patches"
            assert kwargs["metadata"]["privacy_status"] == "private"
            return {"video_id": "video-1", "url": "https://youtu.be/video-1"}

    result = upload_release_video(
        text_file=text_file,
        video_file=video_file,
        provider=FakeProvider(),
        expected_channel_title="Ritzz",
    )

    assert result["video_id"] == "video-1"
    assert result["privacy_status"] == "private"
    assert result["youtube_channel"] == {
        "channel_title": "Ritzz",
        "channel_id": "channel-1",
    }


def test_upload_release_video_rejects_mismatched_channel(tmp_path):
    text_file = _write_text(tmp_path / "Flow_Ready.txt")
    video_file = tmp_path / "Video.mp4"
    video_file.write_bytes(b"mp4")

    class FakeProvider:
        def verify_authenticated_channel(self, expected_title):
            raise RuntimeError("does not match the OAuth token")

        def upload_video(self, **kwargs):
            pytest.fail("A video must not upload to the mismatched channel.")

    with pytest.raises(RuntimeError, match="does not match"):
        upload_release_video(
            text_file=text_file,
            video_file=video_file,
            provider=FakeProvider(),
            expected_channel_title="Ritzz",
        )


def test_youtube_provider_verifies_the_authenticated_channel(tmp_path):
    class FakeRequest:
        def execute(self):
            return {
                "items": [
                    {"id": "channel-1", "snippet": {"title": "Ritzz"}},
                ]
            }

    class FakeChannels:
        def list(self, **kwargs):
            assert kwargs == {"part": "id,snippet", "mine": True}
            return FakeRequest()

    class FakeService:
        def channels(self):
            return FakeChannels()

    provider = YouTubeProvider(
        tmp_path / "client.json",
        tmp_path / "token.json",
        service=FakeService(),
    )

    assert provider.verify_authenticated_channel("Ritzz") == {
        "channel_title": "Ritzz",
        "channel_id": "channel-1",
    }


def test_youtube_provider_rejects_a_mismatched_authenticated_channel(tmp_path):
    class FakeRequest:
        def execute(self):
            return {
                "items": [
                    {"id": "channel-1", "snippet": {"title": "Different"}},
                ]
            }

    class FakeChannels:
        def list(self, **kwargs):
            return FakeRequest()

    class FakeService:
        def channels(self):
            return FakeChannels()

    provider = YouTubeProvider(
        tmp_path / "client.json",
        tmp_path / "token.json",
        service=FakeService(),
    )

    with pytest.raises(RuntimeError, match="does not match"):
        provider.verify_authenticated_channel("Ritzz")


def test_workflow_downloads_release_assets_and_requires_private_approval():
    workflow = Path(".github/workflows/Ritzz_Upload_Manually_Edited_Video.yml").read_text(
        encoding="utf-8"
    )

    assert workflow.startswith("name: Ritzz_Upload_Manually_Edited_Video")
    assert "approve_private_upload:" in workflow
    assert "github.actor == github.repository_owner" in workflow
    assert "--pattern '*.txt'" in workflow
    assert "--pattern '*.mp4'" in workflow
    assert "python scripts/upload_claude_video.py" in workflow
    assert "The video will be uploaded privately." in workflow


def test_upload_sets_the_thumbnail_and_a_thumbnail_failure_does_not_fail_the_upload(tmp_path):
    from scripts.upload_claude_video import find_thumbnail

    text_file = _write_text(tmp_path / "Flow_Ready.txt")
    video_file = tmp_path / "Video.mp4"
    video_file.write_bytes(b"mp4")
    assert find_thumbnail(tmp_path) is None
    thumbnail = tmp_path / "Thumbnail.png"
    thumbnail.write_bytes(b"png")
    assert find_thumbnail(tmp_path) == thumbnail

    class FakeProvider:
        fail = False

        def verify_authenticated_channel(self, expected_title):
            return {"channel_title": expected_title, "channel_id": "channel-1"}

        def upload_video(self, **kwargs):
            return {"video_id": "video-1", "url": "https://youtu.be/video-1"}

        def set_thumbnail(self, *, video_id, thumbnail_file):
            assert video_id == "video-1"
            assert thumbnail_file == thumbnail
            if self.fail:
                raise RuntimeError("channel is not verified for custom thumbnails")

    provider = FakeProvider()
    result = upload_release_video(
        text_file=text_file,
        video_file=video_file,
        provider=provider,
        expected_channel_title="Investigation Affairs",
        thumbnail_file=thumbnail,
    )
    assert result["thumbnail"] == "set"

    provider.fail = True
    result = upload_release_video(
        text_file=text_file,
        video_file=video_file,
        provider=provider,
        expected_channel_title="Investigation Affairs",
        thumbnail_file=thumbnail,
    )
    assert result["video_id"] == "video-1"
    assert result["thumbnail"].startswith("FAILED")


def test_workflow_offers_ia_channel_and_downloads_the_thumbnail():
    workflow = Path(".github/workflows/Ritzz_Upload_Manually_Edited_Video.yml").read_text(
        encoding="utf-8"
    )
    assert "- IA_Channel" in workflow
    assert "inputs.youtube_channel == 'IA_Channel' && secrets.GOOGLE_TOKEN_RITZZ_HISTORY_B64" in workflow
    assert "&& 'Investigation Affairs' ||" in workflow
    assert "- SU_Channel" in workflow and "&& 'Saransh Uncovers' ||" in workflow and "GOOGLE_TOKEN_SAKSHATH_B64" in workflow
    assert "--pattern '[Tt]humbnail.png'" in workflow
    assert "--pattern '[Tt]humbnail.jpg'" in workflow
