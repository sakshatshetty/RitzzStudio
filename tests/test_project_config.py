import pytest

from modules.project.config import (
    VOICE_PROFILES,
    ProductionConfig,
    VoiceProfile,
    get_voice_profile,
)


def test_voice_profiles_map_names_to_provider_and_voice_source():
    marcus = get_voice_profile("MARCUS_ELEVENLABS")
    john = get_voice_profile("john_smallest.ai")

    assert marcus.provider == "elevenlabs"
    assert marcus.voice_id_env == "RITZZ_VOICE_ID"
    assert john.provider == "smallestai"
    assert john.use_project_smallest_voice is True


def test_voice_profile_registry_supports_future_configured_voices(monkeypatch):
    profile = VoiceProfile(provider="elevenlabs", voice_id="future-voice-id")
    monkeypatch.setitem(VOICE_PROFILES, "future_voice", profile)

    assert get_voice_profile("future_voice") == profile


def test_voice_profile_requires_exactly_one_voice_id_source():
    with pytest.raises(ValueError, match="exactly one voice ID source"):
        VoiceProfile(provider="elevenlabs")


def test_smallest_audio_settings_default_to_production_config():
    config = ProductionConfig()

    assert config.smallest_model == "lightning_v3.1_pro"
    assert config.smallest_voice_id == "grant"
    assert config.smallest_language == "en"
    assert config.smallest_speed == 0.85
    assert config.voice_speed == 0.92


def test_production_config_rejects_unsupported_smallest_model():
    with pytest.raises(ValueError, match="smallest_model"):
        ProductionConfig.model_validate({"smallest_model": "lightning_v3.0"})


def test_production_config_accepts_fast_pace_editing_style():
    assert ProductionConfig(editing_style="fast_pace").editing_style == "fast_pace"


def test_production_config_derives_minimum_words_from_duration():
    config = ProductionConfig(target_duration_seconds=360, minimum_duration_seconds=300)
    assert config.words_per_minute == 170
    assert config.minimum_word_count == 850
    nine_minute_config = ProductionConfig(
        target_duration_seconds=540,
        minimum_duration_seconds=540,
    )
    assert nine_minute_config.minimum_word_count == 1530


def test_production_config_rejects_invalid_duration_order():
    with pytest.raises(ValueError, match="minimum_duration_seconds"):
        ProductionConfig(target_duration_seconds=300, minimum_duration_seconds=360)


def test_production_config_allows_no_minimum_scene_hold():
    config = ProductionConfig(scene_minimum_duration_seconds=0.0)

    assert config.scene_minimum_duration_seconds == 0.0


def test_production_config_exposes_validatable_hook_quality_weights():
    config = ProductionConfig(
        hook_quality_weights={"curiosity": 0.7, "open_loop": 0.3}
    )
    assert config.hook_quality_weights == {"curiosity": 0.7, "open_loop": 0.3}

    with pytest.raises(ValueError, match="unsupported dimensions"):
        ProductionConfig(hook_quality_weights={"unrecognized": 1.0})

    with pytest.raises(ValueError, match="at least one positive"):
        ProductionConfig(hook_quality_weights={"curiosity": 0.0})

    with pytest.raises(ValueError, match="topic-independent dimension"):
        ProductionConfig(hook_quality_weights={"modern_relevance": 1.0})