"""Project-level production configuration."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

EditingStyle = Literal["hard_cut", "history", "pro", "fast_pace"]

DURATION_TOLERANCE_SECONDS = 60
DEFAULT_HOOK_QUALITY_WEIGHTS = {
    "curiosity": 0.12,
    "problem_clarity": 0.12,
    "modern_relevance": 0.12,
    "ancient_connection": 0.12,
    "open_loop": 0.12,
    "specificity": 0.09,
    "factual_support": 0.10,
    "visual_potential": 0.06,
    "conversational_quality": 0.05,
    "surprise": 0.03,
    "stakes": 0.02,
    "story_continuity": 0.05,
}


class ProductionConfig(BaseModel):
    editing_style: EditingStyle = "hard_cut"
    target_duration_seconds: int = Field(default=480, ge=1)
    minimum_duration_seconds: int = Field(default=480, ge=1)
    words_per_minute: int = Field(default=170, ge=80, le=220)
    voice_speed: float = Field(default=0.92, ge=0.7, le=1.2)
    smallest_speed: float = Field(default=0.85, ge=0.7, le=1.2)
    smallest_model: Literal[
        "lightning_v3.1_pro",
        "lightning_v3.1",
    ] = "lightning_v3.1_pro"
    smallest_voice_id: str = Field(default="grant", min_length=1)
    smallest_language: str = Field(default="en", min_length=1)
    script_profile: str = "RITZZ_ANCIENT_HUMAN_CURIOSITY"
    scene_minimum_duration_seconds: float = Field(default=3.0, ge=0.0)
    scene_maximum_duration_seconds: float = Field(default=4.0, gt=0, le=10.0)
    constraints: list[str] = Field(default_factory=list)
    hook_quality_weights: dict[str, float] = Field(
        default_factory=lambda: DEFAULT_HOOK_QUALITY_WEIGHTS.copy()
    )

    @model_validator(mode="after")
    def validate_durations(self):
        if self.minimum_duration_seconds > self.target_duration_seconds:
            raise ValueError("minimum_duration_seconds cannot exceed target_duration_seconds")
        if self.scene_minimum_duration_seconds > self.scene_maximum_duration_seconds:
            raise ValueError("scene minimum cannot exceed scene maximum")
        unknown_hook_dimensions = set(self.hook_quality_weights) - set(
            DEFAULT_HOOK_QUALITY_WEIGHTS
        )
        if unknown_hook_dimensions:
            raise ValueError(
                "hook_quality_weights contains unsupported dimensions: "
                + ", ".join(sorted(unknown_hook_dimensions))
            )
        if not self.hook_quality_weights or any(
            weight < 0 for weight in self.hook_quality_weights.values()
        ) or not any(
            dimension != "modern_relevance" and weight > 0
            for dimension, weight in self.hook_quality_weights.items()
        ):
            raise ValueError(
                "hook_quality_weights must contain non-negative weights with "
                "at least one positive topic-independent dimension."
            )
        return self

    @property
    def minimum_word_count(self) -> int:
        return max(1, round(self.minimum_duration_seconds * self.words_per_minute / 60))

    @property
    def minimum_acceptable_duration_seconds(self) -> int:
        return max(
            self.minimum_duration_seconds,
            self.target_duration_seconds - DURATION_TOLERANCE_SECONDS,
        )

    @property
    def maximum_acceptable_duration_seconds(self) -> int:
        return self.target_duration_seconds + DURATION_TOLERANCE_SECONDS


class VoiceProfile(BaseModel):
    provider: Literal["elevenlabs", "smallestai"]
    voice_id: str | None = Field(default=None, min_length=1)
    voice_id_env: str | None = Field(default=None, min_length=1)
    use_project_smallest_voice: bool = False

    @model_validator(mode="after")
    def validate_voice_id_source(self):
        source_count = sum(
            (
                self.voice_id is not None,
                self.voice_id_env is not None,
                self.use_project_smallest_voice,
            )
        )
        if source_count != 1:
            raise ValueError("A voice profile must define exactly one voice ID source.")
        if self.use_project_smallest_voice and self.provider != "smallestai":
            raise ValueError(
                "Only Smallest.ai profiles can use the project Smallest.ai voice ID."
            )
        return self


VOICE_PROFILES = {
    "marcus_elevenlabs": VoiceProfile(
        provider="elevenlabs",
        voice_id_env="RITZZ_VOICE_ID",
    ),
    "john_smallest.ai": VoiceProfile(
        provider="smallestai",
        use_project_smallest_voice=True,
    ),
    "ivo_elevenlabs": VoiceProfile(
        provider="elevenlabs",
        voice_id="c3GG2sqwKDB9oJcA0o6V",
    ),
    "abhay_elevenlabs": VoiceProfile(
        provider="elevenlabs",
        voice_id="E0XZpcnyzAqDnxXoA920",
    ),
    "vyom_smallest.ai": VoiceProfile(
        provider="smallestai",
        voice_id="vyom",
    ),
}


def get_voice_profile(profile_name: str) -> VoiceProfile:
    key = profile_name.strip().casefold()
    try:
        return VOICE_PROFILES[key]
    except KeyError as exc:
        raise ValueError(
            f"Unknown voice profile {profile_name!r}. Available profiles: "
            + ", ".join(sorted(VOICE_PROFILES))
        ) from exc
