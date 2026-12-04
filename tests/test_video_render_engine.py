import math
import shutil
import subprocess
from pathlib import Path

import pytest

from modules.video.models import VideoAssemblyPlan, VideoClip
from modules.video.motion_models import (
    MotionInstruction,
    VideoMotionPlan,
)
from modules.video.pro_director import (
    ProEditPlan,
    ProSceneDirection,
    ProSoundEffectEvent,
)
from modules.video.render_engine import (
    FFmpegVideoRenderer,
)
from modules.video.render_models import VideoRenderRequest

FFMPEG_AVAILABLE = (
    shutil.which("ffmpeg") is not None
    and shutil.which("ffprobe") is not None
)


pytestmark = pytest.mark.skipif(
    not FFMPEG_AVAILABLE,
    reason="FFmpeg/ffprobe not available",
)


def create_test_images(
    tmp_path: Path,
) -> list[Path]:
    """
    Create three valid PNG images using FFmpeg.
    """

    ffmpeg = shutil.which("ffmpeg")

    assert ffmpeg is not None

    colors = [
        "red",
        "green",
        "blue",
    ]

    paths: list[Path] = []

    for index, color in enumerate(
        colors,
        start=1,
    ):
        output_file = (
            tmp_path
            / f"scene_{index:03d}.png"
        )

        command = [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=320x180",
            "-frames:v",
            "1",
            str(output_file),
        ]

        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )

        assert completed.returncode == 0
        assert output_file.exists()
        assert output_file.stat().st_size > 0

        paths.append(
            output_file
        )

    return paths


def create_test_audio(
    tmp_path: Path,
    duration_seconds: float = 3.0,
    channels: int = 1,
) -> Path:
    """Create a valid mono sine-wave WAV file for rendering tests."""

    output_file = (
        tmp_path
        / "narration.wav"
    )
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    completed = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={duration_seconds}",
            "-ac",
            str(channels),
            "-c:a",
            "pcm_s16le",
            str(output_file),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr

    return output_file


def create_assembly_plan(
    image_paths: list[Path],
) -> VideoAssemblyPlan:
    return VideoAssemblyPlan(
        topic="Render Test",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path=str(
                    image_paths[0]
                ),
                start_seconds=0.0,
                duration_seconds=1.0,
                status="ready",
            ),
            VideoClip(
                scene_id="scene_002",
                image_path=str(
                    image_paths[1]
                ),
                start_seconds=1.0,
                duration_seconds=1.0,
                status="ready",
            ),
            VideoClip(
                scene_id="scene_003",
                image_path=str(
                    image_paths[2]
                ),
                start_seconds=2.0,
                duration_seconds=1.0,
                status="ready",
            ),
        ],
        total_duration_seconds=3.0,
        audio_path="narration.wav",
    )


def create_motion_plan() -> VideoMotionPlan:
    return VideoMotionPlan(
        topic="Render Test",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="slow_zoom_in",
                zoom_start=1.0,
                zoom_end=1.1,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            ),
            MotionInstruction(
                scene_id="scene_002",
                start_seconds=1.0,
                duration_seconds=1.0,
                motion="pan_right",
                zoom_start=1.1,
                zoom_end=1.1,
                position_x_start=0.4,
                position_x_end=0.6,
                position_y_start=0.5,
                position_y_end=0.5,
            ),
            MotionInstruction(
                scene_id="scene_003",
                start_seconds=2.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            ),
        ],
        total_duration_seconds=3.0,
    )


def test_create_request(
    tmp_path: Path,
) -> None:
    renderer = FFmpegVideoRenderer()

    request = renderer.create_request(
        tmp_path / "assembly.json",
        tmp_path / "motion.json",
        tmp_path / "output.mp4",
        tmp_path / "narration.wav",
    )

    assert isinstance(
        request,
        VideoRenderRequest,
    )

    assert request.assembly_plan_file == str(
        tmp_path / "assembly.json"
    )

    assert request.motion_plan_file == str(
        tmp_path / "motion.json"
    )

    assert request.output_file == str(
        tmp_path / "output.mp4"
    )

    assert request.audio_file == str(
        tmp_path / "narration.wav"
    )


@pytest.mark.parametrize(
    ("configured", "expected"),
    [("10M", 10_000_000), ("8M", 8_000_000), ("900k", 900_000), ("10000000", 10_000_000)],
)
def test_video_bitrate_is_configurable(configured, expected, monkeypatch):
    monkeypatch.setenv("RITZZ_VIDEO_BITRATE", configured)

    renderer = FFmpegVideoRenderer()

    assert renderer.video_bitrate == configured
    assert renderer.video_bitrate_bps == expected


def test_video_bitrate_configuration_rejects_invalid_values(monkeypatch):
    monkeypatch.setenv("RITZZ_VIDEO_BITRATE", "fast")

    with pytest.raises(ValueError, match="RITZZ_VIDEO_BITRATE"):
        FFmpegVideoRenderer()


def test_audio_loudness_settings_are_configurable(monkeypatch):
    monkeypatch.setenv("RITZZ_AUDIO_TARGET_LUFS", "-16.5")
    monkeypatch.setenv("RITZZ_AUDIO_TRUE_PEAK_CEILING_DBTP", "-1.5")

    renderer = FFmpegVideoRenderer()

    assert renderer.audio_target_lufs == -16.5
    assert renderer.audio_true_peak_ceiling_dbtp == -1.5
    assert renderer.build_audio_filter() == (
        "acompressor=threshold=0.05:ratio=20:attack=5:release=100:makeup=1,"
        "loudnorm=I=-16.5:TP=-2.5:LRA=11"
    )


def test_gemini_watermark_spot_reduction_is_on_by_default_and_can_be_disabled(
    monkeypatch,
):
    assembly_plan = VideoAssemblyPlan(
        topic="Gemini mark",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path="one.png",
                start_seconds=0.0,
                duration_seconds=1.0,
            )
        ],
        total_duration_seconds=1.0,
    )
    motion_plan = VideoMotionPlan(
        topic="Gemini mark",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            )
        ],
        total_duration_seconds=1.0,
    )

    monkeypatch.delenv("RITZZ_REMOVE_GEMINI_WATERMARK", raising=False)
    monkeypatch.delenv("RITZZ_GEMINI_WATERMARK_PROFILE", raising=False)
    default_renderer = FFmpegVideoRenderer()
    assert default_renderer.remove_gemini_watermark is True
    assert default_renderer.gemini_watermark_profile == "JPEG"
    default_filter = default_renderer.build_filter_script(
        assembly_plan,
        motion_plan,
    )
    assert "delogo=x=292:y=150:w=14:h=16:show=0" in default_filter
    masked_filter = default_renderer.build_filter_script(
        assembly_plan,
        motion_plan,
        gemini_mask_file="gemini_mask.pgm",
    )
    assert "removelogo=filename=gemini_mask.pgm" in masked_filter
    assert "delogo=" not in masked_filter

    monkeypatch.setenv("RITZZ_REMOVE_GEMINI_WATERMARK", "false")
    disabled_renderer = FFmpegVideoRenderer()
    assert disabled_renderer.remove_gemini_watermark is False
    disabled_filter = disabled_renderer.build_filter_script(
        assembly_plan,
        motion_plan,
    )
    assert "delogo=" not in disabled_filter


def test_gemini_watermark_setting_rejects_invalid_values(monkeypatch):
    monkeypatch.setenv("RITZZ_REMOVE_GEMINI_WATERMARK", "sometimes")

    with pytest.raises(ValueError, match="RITZZ_REMOVE_GEMINI_WATERMARK"):
        FFmpegVideoRenderer()


def test_gemini_watermark_profile_selects_png_location(monkeypatch):
    monkeypatch.setenv("RITZZ_GEMINI_WATERMARK_PROFILE", "PNG")
    renderer = FFmpegVideoRenderer()

    assert renderer.gemini_watermark_profile == "PNG"
    assert renderer._build_gemini_delogo_filter(320, 180, "PNG") == (
        "delogo=x=284:y=144:w=14:h=16:show=0"
    )


def test_gemini_watermark_profile_rejects_unknown_value(monkeypatch):
    monkeypatch.setenv("RITZZ_GEMINI_WATERMARK_PROFILE", "WEBP")

    with pytest.raises(ValueError, match="RITZZ_GEMINI_WATERMARK_PROFILE"):
        FFmpegVideoRenderer()


def test_gemini_png_mask_is_shifted_from_the_jpeg_anchor():
    mask_file = FFmpegVideoRenderer._create_gemini_watermark_mask(320, 180, "PNG")

    try:
        content = mask_file.read_bytes()
        pixels = content[len(b"P5\n320 180\n255\n") :]
        png_anchor = (
            round((0.9336 - 0.0240) * 320),
            round((0.875 - 0.0340) * 180),
        )
        jpeg_anchor = (round(0.9336 * 320), round(0.875 * 180))

        assert pixels[png_anchor[1] * 320 + png_anchor[0]] > 0
        assert pixels[jpeg_anchor[1] * 320 + jpeg_anchor[0]] == 0
    finally:
        mask_file.unlink(missing_ok=True)


def test_gemini_mask_is_a_valid_pgm_and_contains_a_localized_shape():
    renderer = FFmpegVideoRenderer()
    mask_file = renderer._create_gemini_watermark_mask(320, 180)

    try:
        content = mask_file.read_bytes()
        header = b"P5\n320 180\n255\n"
        assert content.startswith(header)
        pixels = content[len(header) :]
        assert len(pixels) == 320 * 180
        assert 0 < sum(pixel > 0 for pixel in pixels) < 320 * 180
        assert pixels[0] == 0
        sparkle_tips = [
            (round(0.9336 * 320), round(0.85 * 180)),
            (round(0.95 * 320), round(0.875 * 180)),
            (round(0.9336 * 320), round(0.90 * 180)),
            (round(0.917 * 320), round(0.875 * 180)),
        ]
        assert all(
            pixels[y * 320 + x] > 0
            for x, y in sparkle_tips
        )
    finally:
        mask_file.unlink(missing_ok=True)


def test_audio_filter_tightens_true_peak_target_from_measured_qa():
    renderer = FFmpegVideoRenderer()

    adjustments = renderer.adjust_audio_filter_from_measurement(
        integrated_lufs=-15.1,
        true_peak_dbtp=-0.7,
        loudness_tolerance_lu=1.5,
        true_peak_tolerance_db=0.1,
    )

    assert renderer.audio_target_lufs == -14.0
    assert renderer.audio_filter_target_lufs == -14.0
    assert renderer.audio_true_peak_ceiling_dbtp == -1.0
    assert renderer.audio_filter_true_peak_target_dbtp == pytest.approx(-2.7)
    assert adjustments == ["loudnorm true-peak target -2.0 -> -2.7 dBTP"]
    assert "loudnorm=I=-14:TP=-2.7:LRA=11" in renderer.build_audio_filter()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RITZZ_AUDIO_TARGET_LUFS", "loud"),
        ("RITZZ_AUDIO_TARGET_LUFS", "-80"),
        ("RITZZ_AUDIO_TRUE_PEAK_CEILING_DBTP", "2"),
    ],
)
def test_invalid_audio_loudness_settings_are_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match=name):
        FFmpegVideoRenderer()


def test_filter_script_contains_concat() -> None:
    renderer = FFmpegVideoRenderer()

    assembly_plan = VideoAssemblyPlan(
        topic="Test",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path="one.png",
                start_seconds=0.0,
                duration_seconds=1.0,
            ),
            VideoClip(
                scene_id="scene_002",
                image_path="two.png",
                start_seconds=1.0,
                duration_seconds=1.0,
            ),
        ],
        total_duration_seconds=2.0,
    )

    motion_plan = VideoMotionPlan(
        topic="Test",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            ),
            MotionInstruction(
                scene_id="scene_002",
                start_seconds=1.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            ),
        ],
        total_duration_seconds=2.0,
    )

    filter_script = (
        renderer.build_filter_script(
            assembly_plan,
            motion_plan,
        )
    )

    assert "concat=n=2:v=1:a=0" in (
        filter_script
    )

    assert "[vout]" in (
        filter_script
    )

    assert "perspective" not in filter_script
    assert "loop=loop=-1" in filter_script


def test_pro_filter_script_applies_fade_overlay_and_sound_effect_mix(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("RITZZ_FONT_PATH", "C:/Windows/Fonts/arial.ttf")
    images = create_test_images(tmp_path)
    assembly_plan = create_assembly_plan(images)
    motion_plan = create_motion_plan().model_copy(
        update={"editing_style": "pro"}
    )
    motion_plan.instructions[0] = motion_plan.instructions[0].model_copy(
        update={"zoom_end": 1.05}
    )
    pro_plan = ProEditPlan(
        topic=assembly_plan.topic,
        total_duration_seconds=assembly_plan.total_duration_seconds,
        scenes=[
            ProSceneDirection(
                scene_id="scene_001",
                start_seconds=0,
                duration_seconds=1,
            ),
            ProSceneDirection(
                scene_id="scene_002",
                start_seconds=1,
                duration_seconds=1,
                incoming_transition="fade",
                transition_duration_seconds=0.5,
                overlay_text="REVEAL",
                overlay_position="top_center",
            ),
            ProSceneDirection(
                scene_id="scene_003",
                start_seconds=2,
                duration_seconds=1,
            ),
        ],
        sound_effects=[
            ProSoundEffectEvent(
                file_path=str(tmp_path / "whoosh.wav"),
                start_seconds=1,
                cue="transition",
            )
        ],
    )

    filter_script = FFmpegVideoRenderer().build_filter_script(
        assembly_plan,
        motion_plan,
        pro_edit_plan=pro_plan,
    )

    assert "xfade=transition=fade:duration=0.500000:offset=0.500000" in filter_script
    assert "perspective=" in filter_script
    assert "drawtext=fontfile=" in filter_script
    assert "text='REVEAL'" in filter_script
    assert "amix=inputs=2:duration=first" in filter_script
    assert "adelay=1000:all=1" in filter_script
    assert "[aout]" in filter_script


def test_hard_cut_filter_script_does_not_add_pro_processing(tmp_path):
    images = create_test_images(tmp_path)
    filter_script = FFmpegVideoRenderer().build_filter_script(
        create_assembly_plan(images),
        create_motion_plan(),
    )

    assert "xfade=" not in filter_script
    assert "drawtext=" not in filter_script
    assert "amix=" not in filter_script


def test_pro_render_keeps_audio_duration_with_transition_and_sound_effect(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("RITZZ_FONT_PATH", "C:/Windows/Fonts/arial.ttf")
    images = create_test_images(tmp_path)
    assembly_plan = create_assembly_plan(images)
    motion_plan = create_motion_plan().model_copy(
        update={"editing_style": "pro"}
    )
    motion_plan.instructions[0] = motion_plan.instructions[0].model_copy(
        update={"zoom_end": 1.05}
    )
    narration = create_test_audio(tmp_path, duration_seconds=3.0)
    sound_effect = tmp_path / "whoosh.wav"
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    completed = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:sample_rate=48000:duration=0.25",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(sound_effect),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    pro_plan = ProEditPlan(
        topic=assembly_plan.topic,
        total_duration_seconds=assembly_plan.total_duration_seconds,
        scenes=[
            ProSceneDirection(
                scene_id="scene_001",
                start_seconds=0,
                duration_seconds=1,
            ),
            ProSceneDirection(
                scene_id="scene_002",
                start_seconds=1,
                duration_seconds=1,
                incoming_transition="fade",
                transition_duration_seconds=0.5,
                overlay_text="REVEAL",
            ),
            ProSceneDirection(
                scene_id="scene_003",
                start_seconds=2,
                duration_seconds=1,
            ),
        ],
        sound_effects=[
            ProSoundEffectEvent(
                file_path=str(sound_effect),
                start_seconds=1,
                cue="transition",
            )
        ],
    )
    output = tmp_path / "pro-render.mp4"

    FFmpegVideoRenderer().render(
        assembly_plan,
        motion_plan,
        narration,
        output,
        pro_edit_plan=pro_plan,
    )

    probe = FFmpegVideoRenderer()._probe_media(output)
    assert probe["duration_seconds"] == pytest.approx(3.0, abs=0.1)
    assert output.stat().st_size > 0


def test_filter_script_uses_subpixel_perspective_zoom() -> None:
    renderer = FFmpegVideoRenderer()

    assembly_plan = VideoAssemblyPlan(
        topic="Test",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path="one.png",
                start_seconds=0.0,
                duration_seconds=1.0,
            )
        ],
        total_duration_seconds=1.0,
    )

    motion_plan = VideoMotionPlan(
        topic="Test",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="slow_zoom_in",
                zoom_start=1.0,
                zoom_end=1.1,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            )
        ],
        total_duration_seconds=1.0,
    )

    filter_script = (
        renderer.build_filter_script(
            assembly_plan,
            motion_plan,
        )
    )

    assert "perspective=" in (
        filter_script
    )

    assert "fps=30" in (
        filter_script
    )
    assert "eval=frame:interpolation=cubic" in filter_script
    assert "zoompan" not in filter_script
    assert "on/29)*(on/29)*(3-2*(on/29))" in filter_script


def test_static_scene_frames_use_cumulative_sentence_cut_timestamps() -> None:
    renderer = FFmpegVideoRenderer()
    assembly_plan = VideoAssemblyPlan(
        topic="Sentence cuts",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path="one.png",
                start_seconds=0,
                duration_seconds=1.01,
            ),
            VideoClip(
                scene_id="scene_002",
                image_path="two.png",
                start_seconds=1.01,
                duration_seconds=0.21,
            ),
        ],
        total_duration_seconds=1.22,
    )
    motion_plan = VideoMotionPlan(
        topic="Sentence cuts",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id=clip.scene_id,
                start_seconds=clip.start_seconds,
                duration_seconds=clip.duration_seconds,
                motion="static",
                zoom_start=1,
                zoom_end=1,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            )
            for clip in assembly_plan.clips
        ],
        total_duration_seconds=1.22,
    )

    filter_script = renderer.build_filter_script(assembly_plan, motion_plan)

    assert "trim=end_frame=30" in filter_script
    assert "trim=end_frame=7" in filter_script
    assert "concat=n=2:v=1:a=0" in filter_script


def test_plan_mismatch_fails() -> None:
    renderer = FFmpegVideoRenderer()

    assembly_plan = VideoAssemblyPlan(
        topic="One",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path="one.png",
                start_seconds=0.0,
                duration_seconds=1.0,
            )
        ],
        total_duration_seconds=1.0,
    )

    motion_plan = VideoMotionPlan(
        topic="Two",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            )
        ],
        total_duration_seconds=1.0,
    )

    with pytest.raises(
        ValueError,
        match="topic",
    ):
        renderer.build_filter_script(
            assembly_plan,
            motion_plan,
        )


@pytest.mark.parametrize("audio_channels", [1, 2])
def test_render_three_scene_video(
    tmp_path: Path,
    audio_channels: int,
) -> None:
    images = create_test_images(
        tmp_path
    )

    audio = create_test_audio(
        tmp_path,
        duration_seconds=3.0,
        channels=audio_channels,
    )
    source_audio_bytes = audio.read_bytes()

    assembly_plan = (
        create_assembly_plan(
            images
        )
    )

    assembly_plan = (
        assembly_plan.model_copy(
            update={
                "audio_path": str(
                    audio
                )
            }
        )
    )

    motion_plan = create_motion_plan()

    output_file = (
        tmp_path
        / "ritzz_test.mp4"
    )

    renderer = FFmpegVideoRenderer()

    rendered = renderer.render(
        assembly_plan=assembly_plan,
        motion_plan=motion_plan,
        audio_file=audio,
        output_file=output_file,
    )

    assert rendered.exists()
    assert rendered.stat().st_size > 0

    probe = renderer._probe_media(
        rendered
    )

    assert probe["has_video"]
    assert probe["has_audio"]
    assert probe["audio_channels"] == audio_channels
    assert probe["video_codec_name"] == "h264"
    assert audio.read_bytes() == source_audio_bytes
    assert 8_000_000 <= probe["video_bit_rate_bps"] <= 12_000_000
    assert probe["audio_duration_seconds"] == pytest.approx(3.0, abs=0.25)

    assert probe["width"] == 320
    assert probe["height"] == 180

    assert math.isclose(
        probe["fps"],
        30.0,
        abs_tol=0.1,
    )

    assert probe[
        "duration_seconds"
    ] == pytest.approx(
        3.0,
        abs=0.25,
    )
    loudness = renderer.measure_audio_loudness(rendered)
    assert abs(loudness.integrated_lufs - renderer.audio_target_lufs) <= 1.5
    assert loudness.true_peak_dbtp <= renderer.audio_true_peak_ceiling_dbtp + 0.1


def test_default_production_render_is_exactly_1080p_30fps_16_9(
    tmp_path: Path,
) -> None:
    image = create_test_images(tmp_path)[0]
    audio = create_test_audio(tmp_path, duration_seconds=1.0)
    assembly_plan = VideoAssemblyPlan(
        topic="Production format",
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path=str(image),
                start_seconds=0.0,
                duration_seconds=1.0,
            )
        ],
        total_duration_seconds=1.0,
        audio_path=str(audio),
    )
    motion_plan = VideoMotionPlan(
        topic="Production format",
        width=1920,
        height=1080,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            )
        ],
        total_duration_seconds=1.0,
    )
    output = tmp_path / "production_format.mp4"
    renderer = FFmpegVideoRenderer()

    renderer.render(assembly_plan, motion_plan, audio, output)
    probe = renderer._probe_media(output)

    assert probe["width"] == 1920
    assert probe["height"] == 1080
    assert probe["width"] * 9 == probe["height"] * 16
    assert probe["fps"] == 30.0
    assert probe["video_codec_name"] == "h264"
    assert 8_000_000 <= probe["video_bit_rate_bps"] <= 12_000_000


def test_missing_image_fails(
    tmp_path: Path,
) -> None:
    renderer = FFmpegVideoRenderer()

    assembly_plan = VideoAssemblyPlan(
        topic="Test",
        width=320,
        height=180,
        fps=30,
        clips=[
            VideoClip(
                scene_id="scene_001",
                image_path=str(
                    tmp_path
                    / "missing.png"
                ),
                start_seconds=0.0,
                duration_seconds=1.0,
            )
        ],
        total_duration_seconds=1.0,
    )

    motion_plan = VideoMotionPlan(
        topic="Test",
        width=320,
        height=180,
        fps=30,
        instructions=[
            MotionInstruction(
                scene_id="scene_001",
                start_seconds=0.0,
                duration_seconds=1.0,
                motion="static",
                zoom_start=1.0,
                zoom_end=1.0,
                position_x_start=0.5,
                position_x_end=0.5,
                position_y_start=0.5,
                position_y_end=0.5,
            )
        ],
        total_duration_seconds=1.0,
    )

    with pytest.raises(
        FileNotFoundError,
    ):
        renderer.render(
            assembly_plan,
            motion_plan,
            tmp_path / "audio.wav",
            tmp_path / "output.mp4",
        )


def test_large_filter_graph_is_passed_as_a_file_not_a_single_argument(tmp_path, monkeypatch):
    """Linux rejects one argument above 128 KiB (E2BIG); a 196-scene graph is larger."""
    from modules.video.render_engine import FFmpegVideoRenderer
    seen = {}

    class Done:
        returncode = 0
        stdout = "ffmpeg version 7.1 x"
        stderr = ""

    def fake_run(cmd, **kw):
        if "-version" in cmd:
            return Done()
        seen["cmd"] = cmd
        return Done()

    engine = FFmpegVideoRenderer(ffmpeg_path="ffmpeg")
    monkeypatch.setattr("modules.video.render_engine.subprocess.run", fake_run)
    args = engine._filter_script_file_arguments(tmp_path / "g.txt")
    assert args[0] == "-/filter_complex"
    Done.stdout = "ffmpeg version 6.0 x"
    assert engine._filter_script_file_arguments(tmp_path / "g.txt")[0] == "-filter_complex_script"
    assert FFmpegVideoRenderer.FILTER_SCRIPT_FILE_THRESHOLD_CHARS < 100_000


def test_render_works_when_the_filter_graph_is_forced_into_a_file(tmp_path, monkeypatch):
    monkeypatch.setattr(FFmpegVideoRenderer, "FILTER_SCRIPT_FILE_THRESHOLD_CHARS", 0)
    images = create_test_images(tmp_path)
    assembly_plan = create_assembly_plan(images)
    narration = create_test_audio(tmp_path, duration_seconds=3.0)
    out = tmp_path / "from_file.mp4"
    FFmpegVideoRenderer().render(assembly_plan, create_motion_plan(), narration, out)
    assert out.exists() and out.stat().st_size > 0
    assert not list(tmp_path.glob(".*filter_complex*"))
