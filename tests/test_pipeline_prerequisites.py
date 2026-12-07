import base64
import json
from pathlib import Path

import pytest

from modules.project.config import VOICE_PROFILES
from scripts.validate_pipeline_prerequisites import (
    REQUIRED_ENVIRONMENT_VARIABLES,
    validate_prerequisites,
)


def _encoded(payload: dict) -> str:
    return base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")


def _set_valid_environment(monkeypatch):
    for name in REQUIRED_ENVIRONMENT_VARIABLES:
        monkeypatch.setenv(name, "configured")
    monkeypatch.setenv(
        "GOOGLE_CLIENT_SECRETS_B64",
        _encoded({"installed": {"client_id": "client", "client_secret": "secret"}}),
    )
    monkeypatch.setenv(
        "GOOGLE_TOKEN_B64",
        _encoded({"refresh_token": "refresh"}),
    )
    monkeypatch.setenv("SMALLEST_API_KEY", "smallest-test-key")


def test_validate_prerequisites_accepts_configured_secrets(monkeypatch):
    _set_valid_environment(monkeypatch)

    result = validate_prerequisites()

    assert result["oauth_client_json"] == "valid"
    assert result["oauth_token_json"] == "valid"
    assert result["api_calls_made"] == "none"


def test_creative_package_preflight_requires_smallest_ai_and_youtube_credentials(
    monkeypatch,
):
    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("VIDIQ_MCP_API_KEY")
    monkeypatch.delenv("OPENAI_API_KEY")

    result = validate_prerequisites(creative_package=True)

    assert result["required_secrets"] == "3"
    assert result["smallest_api_key"] == "configured"
    assert result["api_calls_made"] == "none"


def test_elevenlabs_preflight_remains_selectable(monkeypatch):
    _set_valid_environment(monkeypatch)
    result = validate_prerequisites(creative_package=True, tts_provider="elevenlabs")
    assert result["required_secrets"] == "4"
    assert result["api_calls_made"] == "none"


def test_voice_profile_preflight_selects_smallest_ai_requirements(monkeypatch):
    _set_valid_environment(monkeypatch)

    result = validate_prerequisites(
        creative_package=True,
        voice_profile="john_smallest.ai",
    )

    assert result["required_secrets"] == "3"
    assert result["smallest_api_key"] == "configured"


def test_voice_profile_preflight_selects_elevenlabs_requirements(monkeypatch):
    _set_valid_environment(monkeypatch)

    result = validate_prerequisites(
        creative_package=True,
        voice_profile="marcus_elevenlabs",
    )

    assert result["required_secrets"] == "4"
    assert result["api_calls_made"] == "none"


def test_voice_profile_preflight_allows_future_configured_voice_id(
    monkeypatch,
):
    from modules.project.config import VOICE_PROFILES, VoiceProfile

    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("RITZZ_VOICE_ID", raising=False)
    monkeypatch.setitem(
        VOICE_PROFILES,
        "future_elevenlabs",
        VoiceProfile(provider="elevenlabs", voice_id="configured-voice-id"),
    )

    result = validate_prerequisites(
        creative_package=True,
        voice_profile="future_elevenlabs",
    )

    assert result["required_secrets"] == "3"


def test_smallest_preflight_rejects_missing_api_key(monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("SMALLEST_API_KEY", raising=False)

    with pytest.raises(ValueError, match="SMALLEST_API_KEY"):
        validate_prerequisites(
            creative_package=True,
            tts_provider="smallestai",
        )


def test_smallestai_preflight_only_needs_api_key_not_audio_settings(monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("SMALLEST_VOICE_ID", raising=False)
    monkeypatch.delenv("SMALLEST_MODEL", raising=False)
    monkeypatch.delenv("SMALLEST_LANGUAGE", raising=False)
    result = validate_prerequisites(creative_package=True, tts_provider="smallestai")
    assert result["smallest_api_key"] == "configured"


def test_v2_workflow_selects_configured_voice_profiles():
    workflow = Path(
        ".github/workflows/ritzz-creative-production-v2.yml"
    ).read_text(encoding="utf-8")
    voice_profile_input = workflow.split(
        "      voice_profile:\n", 1
    )[1].split("      image_type:\n", 1)[0]
    profile_options = [
        line.removeprefix("          - ")
        for line in voice_profile_input.splitlines()
        if line.startswith("          - ")
    ]

    assert "name: RITZZ Creative Package Production_V2" in workflow
    assert "voice_profile:" in workflow
    assert "type: choice" in voice_profile_input
    assert profile_options == list(VOICE_PROFILES)
    assert "default: john_smallest.ai" in workflow
    assert "john_smallest.ai" in profile_options
    assert "narration_provider:" not in workflow
    assert "RITZZ_VOICE_PROFILE: ${{ inputs.voice_profile }}" in workflow
    assert "--voice-profile \"$RITZZ_VOICE_PROFILE\"" in workflow
    assert "needs.validate.outputs.voice_provider == 'smallestai'" in workflow
    assert "secrets.smallestai_api_key" in workflow
    assert "smallest_model:" not in workflow
    assert "smallest_voice_id:" not in workflow
    assert "smallest_language:" not in workflow
    assert "SMALLEST_MODEL:" not in workflow
    assert "SMALLEST_VOICE_ID:" not in workflow
    assert "SMALLEST_LANGUAGE:" not in workflow
    assert "GOOGLE_TTS_SERVICE_ACCOUNT_B64" not in workflow
    assert "REMONA_API_KEY" not in workflow
    assert "chatterbox" not in workflow.casefold()
    assert "name: Cache WhisperX alignment model" in workflow
    assert "uses: actions/cache@v4" in workflow
    assert "TORCH_HOME=$RUNNER_TEMP/torch-cache" in workflow
    assert "tests/test_align_voice_chunks.py" in workflow
    assert "tests/test_smallest_ai_provider.py" in workflow
    assert "requirements-whisperx.txt" in workflow


def test_youtube_upload_preflight_only_requires_youtube_credentials(monkeypatch):
    _set_valid_environment(monkeypatch)
    for name in REQUIRED_ENVIRONMENT_VARIABLES:
        if name not in {"GOOGLE_CLIENT_SECRETS_B64", "GOOGLE_TOKEN_B64"}:
            monkeypatch.delenv(name)

    result = validate_prerequisites(youtube_upload=True)

    assert result["required_secrets"] == "2"
    assert result["oauth_client_json"] == "valid"
    assert result["oauth_token_json"] == "valid"
    assert result["api_calls_made"] == "none"


def test_approval_upload_uses_upload_preflight_and_saves_only_restored_projects():
    workflow = Path(
        ".github/workflows/ritzz-creative-approval-upload.yml"
    ).read_text(encoding="utf-8")

    assert "validate_pipeline_prerequisites.py --youtube-upload" in workflow
    assert "id: restore_project" in workflow
    assert (
        "if: ${{ always() && steps.restore_project.outcome == 'success' }}"
        in workflow
    )


def test_flux_image_model_requires_replicate_token(monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)

    with pytest.raises(ValueError, match="REPLICATE_API_TOKEN"):
        validate_prerequisites(
            creative_package=True,
            image_model="FLUX_SCHNELL",
        )

    monkeypatch.setenv("REPLICATE_API_TOKEN", "configured")
    result = validate_prerequisites(
        creative_package=True,
        image_model="FLUX_SCHNELL",
    )
    assert result["required_secrets"] == "4"


def test_gpt_image_model_does_not_require_replicate_token(monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)

    result = validate_prerequisites(
        creative_package=True,
        image_model="GPT_IMAGE_2",
    )

    assert result["required_secrets"] == "3"


def test_validate_prerequisites_rejects_unknown_image_model(monkeypatch):
    _set_valid_environment(monkeypatch)

    with pytest.raises(ValueError, match="Unsupported image model"):
        validate_prerequisites(
            creative_package=True,
            image_model="UNKNOWN",
        )


def test_storyboard_generation_job_receives_openai_secret():
    workflow = Path(".github/workflows/ritzz-pipeline.yml").read_text(
        encoding="utf-8"
    )
    job = workflow.split("  storyboard-generation:", 1)[1].split(
        "\n  image-generation:", 1
    )[0]

    assert "OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}" in job


def test_image_generation_archives_and_restores_partial_scene_progress():
    workflow = Path(".github/workflows/ritzz-pipeline.yml").read_text(
        encoding="utf-8"
    )
    job = workflow.split("  image-generation:", 1)[1].split(
        "\n  render-video:", 1
    )[0]

    assert "name: Download partial image checkpoint" in job
    assert "resume_from_index == '5'" in job
    assert "endsWith(needs.restore-production.outputs.source_artifact, '-image_generation')" in job
    assert "name: Extract partial image checkpoint" in job
    assert "name: Download storyboard project" in job
    assert "if: always()" in job
    assert "fail --stage image_generation --artifacts image-project.tar.gz" in job
    assert "name: Upload image artifacts\n        if: always()" in job


def test_validate_prerequisites_reports_missing_secret(monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.delenv("ELEVENLABS_API_KEY")

    with pytest.raises(ValueError, match="ELEVENLABS_API_KEY"):
        validate_prerequisites()


def test_validate_prerequisites_rejects_invalid_google_token(monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.setenv("GOOGLE_TOKEN_B64", _encoded({"access_token": "access-only"}))

    with pytest.raises(ValueError, match="OAuth token"):
        validate_prerequisites()


def test_narration_only_needs_voice_secrets_but_not_google(monkeypatch):
    for name in (
        "GOOGLE_CLIENT_SECRETS_B64",
        "GOOGLE_TOKEN_B64",
        "ELEVENLABS_API_KEY",
        "RITZZ_VOICE_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SMALLEST_API_KEY", "smallest-test-key")

    result = validate_prerequisites(
        narration_only=True, voice_profile="vyom_smallest.ai"
    )

    assert result["api_calls_made"] == "none"
    assert result["smallest_api_key"] == "configured"


def test_narration_only_still_requires_voice_secret(monkeypatch):
    monkeypatch.delenv("SMALLEST_API_KEY", raising=False)

    with pytest.raises(ValueError, match="SMALLEST_API_KEY"):
        validate_prerequisites(narration_only=True, voice_profile="vyom_smallest.ai")


def test_narration_only_cannot_combine_with_other_modes():
    with pytest.raises(ValueError, match="cannot be combined"):
        validate_prerequisites(narration_only=True, creative_package=True)
