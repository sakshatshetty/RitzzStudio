import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from modules.video.engine import VideoAssemblyEngine
from modules.video.models import VideoAssemblyPlan
from modules.video.motion_engine import VideoMotionEngine
from modules.video.motion_models import VideoMotionPlan
from modules.video.pro_director import ProEditPlan
from modules.video.render_models import (
    AudioLoudnessMeasurement,
    VideoRenderRequest,
    VideoRenderResult,
)


class FFmpegVideoRenderer:
    """
    Renders the Ritzz video using FFmpeg.

    This renderer:
    - Uses the synchronized video timeline.
    - Applies zoom/pan motion.
    - Uses hard cuts between scenes.
    - Adds narration audio.
    - Supports configurable output resolution and FPS.
    - Validates the final MP4 with ffprobe.
    """

    DEFAULT_CODEC = "libx264"
    DEFAULT_PRESET = "medium"
    DEFAULT_VIDEO_BITRATE = "10M"
    DEFAULT_AUDIO_CODEC = "aac"
    DEFAULT_AUDIO_BITRATE = "192k"
    DEFAULT_AUDIO_TARGET_LUFS = -14.0
    DEFAULT_AUDIO_TRUE_PEAK_CEILING_DBTP = -1.0
    AUDIO_LOUDNESS_RANGE_LU = 11.0
    AUDIO_TRUE_PEAK_CODEC_HEADROOM_DB = 1.0
    VIDEO_BITRATE_TOLERANCE = 0.20

    # Approximate outline of the Gemini sparkle seen in the project's 16:9
    # images. A shaped mask avoids modifying the surrounding scene rectangle.
    GEMINI_WATERMARK_POLYGON = (
        (0.9336, 0.8333),
        (0.9414, 0.8611),
        (0.9570, 0.8750),
        (0.9414, 0.8889),
        (0.9336, 0.9167),
        (0.9232, 0.8889),
        (0.9108, 0.8750),
        (0.9232, 0.8611),
    )
    GEMINI_WATERMARK_RECT = (0.9108, 0.8333, 0.0462, 0.0834)
    # Offsets select the fixed Flow watermark anchor chosen in the workflow.
    # Filenames and image extensions are not inspected.
    GEMINI_WATERMARK_PROFILE_OFFSETS = {
        "JPEG": (0.0, 0.0),
        "PNG": (-0.0240, -0.0340),
    }
    # The PNG Flow mark has a broader soft edge than the JPEG mark. Expand
    # only its inpainting mask around the sparkle center so faint outer pixels
    # are included without changing the JPEG cleanup region.
    GEMINI_WATERMARK_PROFILE_MASK_SCALE = {
        "JPEG": (1.0, 1.0),
        "PNG": (1.4, 1.15),
    }

    DURATION_TOLERANCE_SECONDS = 0.25
    # Linux limits one argument to 128 KiB; stay well below it.
    FILTER_SCRIPT_FILE_THRESHOLD_CHARS = 60_000
    _EBU_R128_SUMMARY_PATTERN = re.compile(
        r"Integrated loudness:\s*I:\s*"
        r"(-?(?:\d+(?:\.\d*)?|\.\d+))\s*LUFS"
        r".*?True peak:\s*Peak:\s*"
        r"(-?(?:\d+(?:\.\d*)?|\.\d+))\s*dBFS",
        re.DOTALL,
    )

    def __init__(
        self,
        ffmpeg_path: str | None = None,
        ffprobe_path: str | None = None,
        *,
        remove_gemini_watermark: bool | None = None,
    ) -> None:
        self.ffmpeg_path = (
            ffmpeg_path
            or os.getenv("RITZZ_FFMPEG_PATH")
            or shutil.which("ffmpeg")
        )

        self.ffprobe_path = (
            ffprobe_path
            or os.getenv("RITZZ_FFPROBE_PATH")
            or shutil.which("ffprobe")
        )
        self.remove_gemini_watermark = self._parse_bool_setting(
            "RITZZ_REMOVE_GEMINI_WATERMARK",
            default=True,
            value=remove_gemini_watermark,
        )
        self.gemini_watermark_profile = self._parse_gemini_watermark_profile()
        self.video_bitrate = os.getenv(
            "RITZZ_VIDEO_BITRATE",
            self.DEFAULT_VIDEO_BITRATE,
        ).strip()
        self.video_bitrate_bps = self._parse_bitrate(self.video_bitrate)
        self.audio_target_lufs = self._parse_audio_setting(
            "RITZZ_AUDIO_TARGET_LUFS",
            self.DEFAULT_AUDIO_TARGET_LUFS,
            minimum=-70.0,
            maximum=-5.0,
        )
        self.audio_true_peak_ceiling_dbtp = self._parse_audio_setting(
            "RITZZ_AUDIO_TRUE_PEAK_CEILING_DBTP",
            self.DEFAULT_AUDIO_TRUE_PEAK_CEILING_DBTP,
            minimum=-9.0,
            maximum=0.0,
        )
        self.audio_filter_target_lufs = self.audio_target_lufs
        self.audio_filter_true_peak_target_dbtp = max(
            -9.0,
            self.audio_true_peak_ceiling_dbtp
            - self.AUDIO_TRUE_PEAK_CODEC_HEADROOM_DB,
        )

        if not self.ffmpeg_path:
            raise FileNotFoundError(
                "FFmpeg executable was not found. "
                "Install FFmpeg or configure "
                "RITZZ_FFMPEG_PATH."
            )

        if not self.ffprobe_path:
            raise FileNotFoundError(
                "ffprobe executable was not found. "
                "Install FFmpeg or configure "
                "RITZZ_FFPROBE_PATH."
            )

    @staticmethod
    def _parse_gemini_watermark_profile() -> str:
        value = os.getenv("RITZZ_GEMINI_WATERMARK_PROFILE", "JPEG")
        normalized = value.strip().upper()
        if normalized not in {"JPEG", "PNG"}:
            raise ValueError(
                "RITZZ_GEMINI_WATERMARK_PROFILE must be JPEG or PNG."
            )
        return normalized

    @classmethod
    def _watermark_profile_offset(cls, profile: str) -> tuple[float, float]:
        normalized = profile.strip().upper()
        try:
            return cls.GEMINI_WATERMARK_PROFILE_OFFSETS[normalized]
        except KeyError as exc:
            raise ValueError("Watermark profile must be JPEG or PNG.") from exc

    @staticmethod
    def _parse_bool_setting(
        name: str,
        *,
        default: bool,
        value: bool | None = None,
    ) -> bool:
        if value is not None:
            if not isinstance(value, bool):
                raise ValueError(f"{name} must be true or false.")
            return value

        configured = os.getenv(name)
        if configured is None:
            return default
        normalized = configured.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
        raise ValueError(f"{name} must be true or false.")

    @classmethod
    def _build_gemini_delogo_filter(
        cls,
        width: int,
        height: int,
        profile: str = "JPEG",
    ) -> str:
        """Build a proportional FFmpeg delogo filter for 16:9 Gemini art."""

        x_ratio, y_ratio, width_ratio, height_ratio = (
            cls.GEMINI_WATERMARK_RECT
        )
        offset_x, offset_y = cls._watermark_profile_offset(profile)
        x_ratio += offset_x
        y_ratio += offset_y

        def even_coordinate(value: float) -> int:
            return max(0, int(round(value / 2.0) * 2))

        x = even_coordinate(width * x_ratio)
        y = even_coordinate(height * y_ratio)
        box_width = max(2, even_coordinate(width * width_ratio))
        box_height = max(2, even_coordinate(height * height_ratio))
        box_width = min(box_width, max(2, width - x))
        box_height = min(box_height, max(2, height - y))
        return (
            f"delogo=x={x}:y={y}:w={box_width}:h={box_height}:show=0"
        )

    @classmethod
    def _create_gemini_watermark_mask(
        cls,
        width: int,
        height: int,
        profile: str = "JPEG",
    ) -> Path:
        """Write an FFmpeg PGM mask for the Gemini sparkle in the render."""

        offset_x, offset_y = cls._watermark_profile_offset(profile)
        normalized_profile = profile.strip().upper()
        scale_x, scale_y = cls.GEMINI_WATERMARK_PROFILE_MASK_SCALE[
            normalized_profile
        ]
        polygon = cls.GEMINI_WATERMARK_POLYGON
        center_x = sum(x_ratio for x_ratio, _ in polygon) / len(polygon)
        center_y = sum(y_ratio for _, y_ratio in polygon) / len(polygon)
        points = [
            (
                round(
                    (
                        center_x
                        + (x_ratio - center_x) * scale_x
                        + offset_x
                    )
                    * width
                ),
                round(
                    (
                        center_y
                        + (y_ratio - center_y) * scale_y
                        + offset_y
                    )
                    * height
                ),
            )
            for x_ratio, y_ratio in polygon
        ]
        x_min = max(0, min(x for x, _ in points))
        x_max = min(width - 1, max(x for x, _ in points))
        y_min = max(0, min(y for _, y in points))
        y_max = min(height - 1, max(y for _, y in points))
        pixels = bytearray(width * height)

        for y in range(y_min, y_max + 1):
            for x in range(x_min, x_max + 1):
                inside = False
                previous_x, previous_y = points[-1]
                for current_x, current_y in points:
                    if (current_y > y) != (previous_y > y):
                        crossing_x = (
                            (previous_x - current_x)
                            * (y - current_y)
                            / (previous_y - current_y)
                            + current_x
                        )
                        if x < crossing_x:
                            inside = not inside
                    previous_x, previous_y = current_x, current_y
                if inside:
                    pixels[y * width + x] = 255

        mask_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                suffix=".pgm",
                prefix=".ritzz_gemini_mask_",
                dir=Path.cwd(),
                delete=False,
            ) as mask_file:
                mask_path = Path(mask_file.name)
                mask_file.write(f"P5\n{width} {height}\n255\n".encode("ascii"))
                mask_file.write(pixels)
            return mask_path
        except Exception:
            if mask_path is not None:
                mask_path.unlink(missing_ok=True)
            raise

    def remove_gemini_watermark_from_image(
        self,
        source_file: str | Path,
        output_file: str | Path,
    ) -> Path:
        """Remove the Gemini sparkle from a still image using the render mask."""

        source_path = Path(source_file)
        output_path = Path(output_file)
        if not source_path.is_file() or source_path.stat().st_size == 0:
            raise FileNotFoundError(
                f"Thumbnail image is missing or empty: {source_path}"
            )
        if source_path.resolve() == output_path.resolve():
            raise ValueError(
                "Watermark removal must write to a separate image file."
            )

        if not self.remove_gemini_watermark:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, output_path)
            return output_path

        probe = self._probe_media(source_path)
        width = probe["width"]
        height = probe["height"]
        if width <= 0 or height <= 0:
            raise ValueError(f"Thumbnail has invalid dimensions: {source_path}")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        mask_file = self._create_gemini_watermark_mask(
            width, height, self.gemini_watermark_profile
        )
        try:
            command = [
                self.ffmpeg_path,
                "-y",
                "-i",
                str(source_path),
                "-vf",
                f"removelogo=filename={mask_file.name}",
                "-frames:v",
                "1",
                str(output_path),
            ]
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0:
                raise RuntimeError(
                    "FFmpeg could not remove the Gemini watermark from the "
                    f"thumbnail.\n{completed.stderr}"
                )
            if not output_path.is_file() or output_path.stat().st_size == 0:
                raise RuntimeError(
                    "FFmpeg did not create the processed thumbnail image."
                )
            return output_path
        finally:
            mask_file.unlink(missing_ok=True)

    @staticmethod
    def _parse_bitrate(value: str) -> int:
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*", value)
        if match is None:
            raise ValueError(
                "RITZZ_VIDEO_BITRATE must be a positive number optionally "
                "followed by k or M, for example 10M."
            )
        magnitude = float(match.group(1))
        multiplier = {"": 1, "k": 1_000, "m": 1_000_000}[
            match.group(2).lower()
        ]
        bitrate = int(magnitude * multiplier)
        if bitrate <= 0:
            raise ValueError("RITZZ_VIDEO_BITRATE must be greater than zero.")
        return bitrate

    @staticmethod
    def _parse_audio_setting(
        name: str,
        default: float,
        *,
        minimum: float,
        maximum: float,
    ) -> float:
        value = os.getenv(name)
        if value is None:
            return default
        try:
            parsed = float(value)
        except ValueError as exc:
            raise ValueError(f"{name} must be a number.") from exc
        if not math.isfinite(parsed) or not minimum <= parsed <= maximum:
            raise ValueError(
                f"{name} must be between {minimum:g} and {maximum:g}."
            )
        return parsed

    # -----------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------

    def create_request(
        self,
        assembly_plan_file: str | Path,
        motion_plan_file: str | Path,
        output_file: str | Path,
        audio_file: str | Path | None = None,
    ) -> VideoRenderRequest:
        """
        Create a typed render request.
        """

        return VideoRenderRequest(
            assembly_plan_file=str(
                assembly_plan_file
            ),
            motion_plan_file=str(
                motion_plan_file
            ),
            output_file=str(
                output_file
            ),
            audio_file=(
                str(audio_file)
                if audio_file is not None
                else None
            ),
        )

    def run(
        self,
        request: VideoRenderRequest,
    ) -> VideoRenderResult:
        """
        Render a video and return a structured result.
        """

        try:
            assembly_plan = (
                VideoAssemblyEngine.load_plan(
                    request.assembly_plan_file
                )
            )

            motion_plan = (
                VideoMotionEngine.load_plan(
                    request.motion_plan_file
                )
            )

            audio_path = (
                Path(request.audio_file)
                if request.audio_file
                else self._get_audio_from_plan(
                    assembly_plan
                )
            )

            output_path = Path(
                request.output_file
            )

            self.render(
                assembly_plan=assembly_plan,
                motion_plan=motion_plan,
                audio_file=audio_path,
                output_file=output_path,
            )

            probe = self._probe_media(
                output_path
            )
            loudness = self.measure_audio_loudness(output_path)

            return VideoRenderResult(
                status="completed",
                output_file=str(
                    output_path
                ),
                duration_seconds=probe[
                    "duration_seconds"
                ],
                width=probe[
                    "width"
                ],
                height=probe[
                    "height"
                ],
                fps=probe[
                    "fps"
                ],
                file_size_bytes=(
                    output_path.stat().st_size
                ),
                integrated_lufs=loudness.integrated_lufs,
                true_peak_dbtp=loudness.true_peak_dbtp,
                error_message=None,
            )

        except Exception as exc:
            return VideoRenderResult(
                status="failed",
                output_file=None,
                duration_seconds=0,
                width=0,
                height=0,
                fps=0,
                file_size_bytes=0,
                integrated_lufs=None,
                true_peak_dbtp=None,
                error_message=str(exc),
            )

    def render(
        self,
        assembly_plan: VideoAssemblyPlan,
        motion_plan: VideoMotionPlan,
        audio_file: str | Path,
        output_file: str | Path,
        *,
        pro_edit_plan: ProEditPlan | None = None,
    ) -> Path:
        """
        Render the synchronized plan to MP4.
        """

        self._validate_plans(
            assembly_plan,
            motion_plan,
        )
        if motion_plan.editing_style == "pro" and pro_edit_plan is None:
            raise ValueError("Pro rendering requires a Pro edit plan.")
        if motion_plan.editing_style != "pro" and pro_edit_plan is not None:
            raise ValueError("A Pro edit plan can only be used with Pro editing style.")
        if pro_edit_plan is not None:
            self._validate_pro_edit_plan(assembly_plan, pro_edit_plan)

        audio_path = Path(
            audio_file
        )

        if not audio_path.exists():
            raise FileNotFoundError(
                f"Audio file not found: {audio_path}"
            )

        if not audio_path.is_file():
            raise ValueError(
                f"Audio path is not a file: {audio_path}"
            )

        if audio_path.stat().st_size <= 0:
            raise ValueError(
                f"Audio file is empty: {audio_path}"
            )

        audio_probe = self._probe_media(
            audio_path
        )

        audio_duration = (
            audio_probe["duration_seconds"]
        )

        if abs(
            audio_duration
            - assembly_plan.total_duration_seconds
        ) > self.DURATION_TOLERANCE_SECONDS:
            raise ValueError(
                "Audio duration does not match "
                "the synchronized video duration. "
                f"Audio={audio_duration:.3f}s, "
                f"Plan={assembly_plan.total_duration_seconds:.3f}s."
            )

        image_paths = [
            Path(clip.image_path)
            for clip in assembly_plan.clips
        ]

        for image_path in image_paths:
            self._validate_image(
                image_path
            )

        sound_effect_paths = (
            [Path(event.file_path) for event in pro_edit_plan.sound_effects]
            if pro_edit_plan is not None
            else []
        )
        for sound_effect_path in sound_effect_paths:
            if (
                not sound_effect_path.is_file()
                or sound_effect_path.stat().st_size <= 0
            ):
                raise FileNotFoundError(
                    f"Pro sound effect is missing or empty: {sound_effect_path}"
                )

        output_path = Path(
            output_file
        )

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        gemini_mask_file = (
            self._create_gemini_watermark_mask(
                assembly_plan.width,
                assembly_plan.height,
                self.gemini_watermark_profile,
            )
            if self.remove_gemini_watermark
            else None
        )
        try:
            filter_script = self.build_filter_script(
                assembly_plan,
                motion_plan,
                gemini_mask_file=gemini_mask_file,
                pro_edit_plan=pro_edit_plan,
                audio_input_index=len(image_paths),
                first_sound_effect_input_index=len(image_paths) + 1,
            )
        except Exception:
            if gemini_mask_file is not None:
                gemini_mask_file.unlink(missing_ok=True)
            raise

        command = [
            self.ffmpeg_path,
            "-y",
        ]

        for image_path in image_paths:
            command.extend(
                [
                    "-i",
                    str(image_path),
                ]
            )

        audio_input_index = len(
            image_paths
        )

        command.extend(
            [
                "-i",
                str(audio_path),
            ]
        )
        for sound_effect_path in sound_effect_paths:
            command.extend(["-i", str(sound_effect_path)])

        # Long videos produce a filter graph above the 128 KiB single-argument
        # limit on Linux (E2BIG), so a large graph is passed as a file.
        filter_script_file = None
        if len(filter_script) > self.FILTER_SCRIPT_FILE_THRESHOLD_CHARS:
            filter_script_file = output_path.with_name(
                f".{output_path.stem}.filter_complex.txt"
            )
            filter_script_file.write_text(filter_script, encoding="utf-8")
            command.extend(self._filter_script_file_arguments(filter_script_file))
        else:
            command.extend(["-filter_complex", filter_script])
        command.extend(
            [
                "-map",
                "[vout]",
            ]
        )
        if pro_edit_plan is None:
            command.extend(
                [
                    "-map",
                    f"{audio_input_index}:a:0",
                    "-af",
                    self.build_audio_filter(),
                ]
            )
        else:
            command.extend(["-map", "[aout]"])
        command.extend(
            [
                "-t",
                f"{assembly_plan.total_duration_seconds:.3f}",
                "-c:v",
                self.DEFAULT_CODEC,
                "-preset",
                self.DEFAULT_PRESET,
                "-b:v",
                self.video_bitrate,
                "-minrate",
                self.video_bitrate,
                "-maxrate",
                self.video_bitrate,
                "-bufsize",
                str(self.video_bitrate_bps * 2),
                "-x264-params",
                "nal-hrd=cbr",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                self.DEFAULT_AUDIO_CODEC,
                "-b:a",
                self.DEFAULT_AUDIO_BITRATE,
                "-movflags",
                "+faststart",
                str(output_path),
            ]
        )

        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
            )
        finally:
            if filter_script_file is not None:
                filter_script_file.unlink(missing_ok=True)
            if gemini_mask_file is not None:
                gemini_mask_file.unlink(missing_ok=True)

        if completed.returncode != 0:
            raise RuntimeError(
                "FFmpeg rendering failed.\n"
                f"Command: {' '.join(command)}\n"
                f"STDOUT:\n{completed.stdout}\n"
                f"STDERR:\n{completed.stderr}"
            )

        if not output_path.exists():
            raise RuntimeError(
                "FFmpeg completed but the output "
                f"file was not created: {output_path}"
            )

        if output_path.stat().st_size <= 0:
            raise RuntimeError(
                "FFmpeg created an empty output file: "
                f"{output_path}"
            )

        self._validate_rendered_output(
            output_path,
            assembly_plan,
        )

        return output_path

    def build_audio_filter(self) -> str:
        return (
            "acompressor=threshold=0.05:ratio=20:attack=5:release=100:makeup=1,"
            f"loudnorm=I={self.audio_filter_target_lufs:g}:"
            f"TP={self.audio_filter_true_peak_target_dbtp:g}:"
            f"LRA={self.AUDIO_LOUDNESS_RANGE_LU:g}"
        )

    def adjust_audio_filter_from_measurement(
        self,
        *,
        integrated_lufs: float | None,
        true_peak_dbtp: float | None,
        loudness_tolerance_lu: float,
        true_peak_tolerance_db: float,
    ) -> list[str]:
        """Tighten filter targets from measured render QA for the next attempt."""
        adjustments: list[str] = []
        if integrated_lufs is not None and math.isfinite(integrated_lufs):
            deviation = self.audio_target_lufs - integrated_lufs
            if abs(deviation) > loudness_tolerance_lu:
                previous = self.audio_filter_target_lufs
                self.audio_filter_target_lufs = min(
                    -5.0,
                    max(-70.0, previous + deviation),
                )
                adjustments.append(
                    "loudnorm target "
                    f"{previous:.1f} -> {self.audio_filter_target_lufs:.1f} LUFS"
                )

        if true_peak_dbtp is not None and math.isfinite(true_peak_dbtp):
            maximum_peak = (
                self.audio_true_peak_ceiling_dbtp + true_peak_tolerance_db
            )
            excess = true_peak_dbtp - maximum_peak
            if excess > 0:
                previous = self.audio_filter_true_peak_target_dbtp
                reduction = max(0.5, excess + 0.5)
                self.audio_filter_true_peak_target_dbtp = max(
                    -9.0,
                    previous - reduction,
                )
                if self.audio_filter_true_peak_target_dbtp < previous:
                    adjustments.append(
                        "loudnorm true-peak target "
                        f"{previous:.1f} -> "
                        f"{self.audio_filter_true_peak_target_dbtp:.1f} dBTP"
                    )
        return adjustments

    def measure_audio_loudness(
        self,
        media_file: str | Path,
    ) -> AudioLoudnessMeasurement:
        command = [
            self.ffmpeg_path,
            "-hide_banner",
            "-nostats",
            "-i",
            str(media_file),
            "-map",
            "0:a:0",
            "-af",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                f"FFmpeg loudness measurement failed for {media_file}.\n"
                f"{completed.stderr}"
            )
        match = self._EBU_R128_SUMMARY_PATTERN.search(completed.stderr)
        if match is None:
            raise ValueError(
                "FFmpeg did not report finite integrated loudness and true peak; "
                "the audio may be silent or too short to measure."
            )
        integrated_lufs, true_peak_dbtp = map(float, match.groups())
        if not math.isfinite(integrated_lufs) or not math.isfinite(true_peak_dbtp):
            raise ValueError(
                "FFmpeg reported non-finite integrated loudness or true peak."
            )
        return AudioLoudnessMeasurement(
            integrated_lufs=integrated_lufs,
            true_peak_dbtp=true_peak_dbtp,
        )

    # -----------------------------------------------------------------
    # Filter generation
    # -----------------------------------------------------------------

    def _filter_script_file_arguments(self, script_file: Path) -> list[str]:
        """ffmpeg 7+ reads a filter graph with -/filter_complex FILE; older builds
        use -filter_complex_script, which ffmpeg 8+ removed."""
        try:
            banner = subprocess.run(
                [self.ffmpeg_path, "-version"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout
            match = re.search(r"ffmpeg version\s+[nN]?(\d+)", banner)
            major = int(match.group(1)) if match else 7
        except OSError:
            major = 7
        if major >= 7:
            return ["-/filter_complex", str(script_file)]
        return ["-filter_complex_script", str(script_file)]

    def build_filter_script(
        self,
        assembly_plan: VideoAssemblyPlan,
        motion_plan: VideoMotionPlan,
        *,
        gemini_mask_file: str | Path | None = None,
        pro_edit_plan: ProEditPlan | None = None,
        audio_input_index: int | None = None,
        first_sound_effect_input_index: int | None = None,
    ) -> str:
        """
        Build the FFmpeg filter graph.

        Every scene is rendered independently and then
        concatenated using normal hard cuts.
        """

        self._validate_plans(
            assembly_plan,
            motion_plan,
        )
        if pro_edit_plan is not None:
            self._validate_pro_edit_plan(assembly_plan, pro_edit_plan)
            if motion_plan.editing_style != "pro":
                raise ValueError("A Pro edit plan requires Pro editing style.")
        elif motion_plan.editing_style == "pro":
            raise ValueError("Pro rendering requires a Pro edit plan.")

        filters: list[str] = []
        directions = (
            {scene.scene_id: scene for scene in pro_edit_plan.scenes}
            if pro_edit_plan is not None
            else {}
        )

        video_labels: list[str] = []
        if not self.remove_gemini_watermark:
            gemini_removal_filter = ""
        elif gemini_mask_file is not None:
            mask_name = Path(gemini_mask_file).name
            gemini_removal_filter = f"removelogo=filename={mask_name},"
        else:
            gemini_removal_filter = (
                self._build_gemini_delogo_filter(
                    assembly_plan.width,
                    assembly_plan.height,
                    self.gemini_watermark_profile,
                )
                + ","
            )

        for index, (
            clip,
            instruction,
        ) in enumerate(
            zip(
                assembly_plan.clips,
                motion_plan.instructions,
            )
        ):
            input_label = (
                f"[{index}:v]"
            )

            output_label = (
                f"[v{index}]"
            )

            video_labels.append(
                output_label
            )

            direction = directions.get(clip.scene_id)
            start_frame = round(clip.start_seconds * assembly_plan.fps)
            end_frame = round(
                (clip.start_seconds + clip.duration_seconds)
                * assembly_plan.fps
            )
            frames = max(1, end_frame - start_frame)
            if (
                direction is not None
                and direction.incoming_transition == "fade"
            ):
                frames += max(
                    1,
                    round(
                        direction.transition_duration_seconds
                        * assembly_plan.fps
                    ),
                )

            denominator = max(
                frames - 1,
                1,
            )

            progress_expression = f"on/{denominator}"
            eased_progress_expression = (
                f"({progress_expression})*({progress_expression})"
                f"*(3-2*({progress_expression}))"
            )

            zoom_expression = (
                f"{instruction.zoom_start:.6f}"
                f"+("
                f"{instruction.zoom_end:.6f}"
                f"-"
                f"{instruction.zoom_start:.6f}"
                f")*{eased_progress_expression}"
            )

            x_expression = (
                f"(iw-iw/zoom)*("
                f"{instruction.position_x_start:.6f}"
                f"+("
                f"{instruction.position_x_end:.6f}"
                f"-"
                f"{instruction.position_x_start:.6f}"
                f")*{eased_progress_expression}"
                f")"
            )

            y_expression = (
                f"(ih-ih/zoom)*("
                f"{instruction.position_y_start:.6f}"
                f"+("
                f"{instruction.position_y_end:.6f}"
                f"-"
                f"{instruction.position_y_start:.6f}"
                f")*{eased_progress_expression}"
                f")"
            )

            if instruction.motion == "static":
                pro_output_filter = (
                    ",format=yuv444p,settb=AVTB"
                    if pro_edit_plan is not None
                    else ""
                )
                filter_expression = (
                    f"{input_label}"
                    f"loop=loop=-1:size=1:start=0,"
                    f"scale="
                    f"{assembly_plan.width}:"
                    f"{assembly_plan.height}:"
                    f"force_original_aspect_ratio=decrease,"
                    f"pad="
                    f"{assembly_plan.width}:"
                    f"{assembly_plan.height}:"
                    f"(ow-iw)/2:"
                    f"(oh-ih)/2,"
                    f"{gemini_removal_filter}"
                    f"setsar=1,"
                    f"fps={assembly_plan.fps},"
                    f"trim=end_frame={frames},"
                    f"setpts=PTS-STARTPTS"
                    f"{pro_output_filter}"
                    f"{output_label}"
                )
                filters.append(filter_expression)
                continue

            # Smooth zoom/pan. ffmpeg's zoompan rounds its crop window to whole
            # pixels, so a slow 5% zoom moves in uneven 0/1 px steps and the
            # picture looks like it is shaking. perspective (eval=frame, cubic)
            # takes fractional source corners, so every frame moves by its exact
            # share and the motion is even.
            width_px = assembly_plan.width
            height_px = assembly_plan.height
            pos_x = (
                f"({instruction.position_x_start:.6f}"
                f"+({instruction.position_x_end:.6f}"
                f"-{instruction.position_x_start:.6f})"
                f"*{eased_progress_expression})"
            )
            pos_y = (
                f"({instruction.position_y_start:.6f}"
                f"+({instruction.position_y_end:.6f}"
                f"-{instruction.position_y_start:.6f})"
                f"*{eased_progress_expression})"
            )
            view_w = f"({width_px}/({zoom_expression}))"
            view_h = f"({height_px}/({zoom_expression}))"
            left = f"(({width_px}-{view_w})*{pos_x})"
            top = f"(({height_px}-{view_h})*{pos_y})"
            right = f"({left}+{view_w})"
            bottom = f"({top}+{view_h})"

            filter_expression = (
                f"{input_label}"
                f"scale="
                f"{assembly_plan.width}:"
                f"{assembly_plan.height}:"
                f"force_original_aspect_ratio=decrease,"
                f"pad="
                f"{assembly_plan.width}:"
                f"{assembly_plan.height}:"
                f"(ow-iw)/2:"
                f"(oh-ih)/2,"
                f"{gemini_removal_filter}"
                f"setsar=1,"
                f"format=yuv444p,"
                f"loop=loop=-1:size=1:start=0,"
                f"perspective="
                f"x0='{left}':y0='{top}':"
                f"x1='{right}':y1='{top}':"
                f"x2='{left}':y2='{bottom}':"
                f"x3='{right}':y3='{bottom}':"
                f"eval=frame:interpolation=cubic:sense=source,"
                f"fps={assembly_plan.fps},"
                f"trim=end_frame={frames},"
                f"setpts=PTS-STARTPTS"
                f"{',format=yuv444p,settb=AVTB' if pro_edit_plan is not None else ''}"
                f"{output_label}"
            )

            filters.append(
                filter_expression
            )

        if pro_edit_plan is None:
            concat_inputs = "".join(video_labels)
            filters.append(
                f"{concat_inputs}"
                f"concat=n={len(video_labels)}:v=1:a=0[vconcat]"
            )
            filters.append("[vconcat]format=yuv420p[vout]")
            return ";\n".join(filters) + ";\n"

        combined_label = video_labels[0]
        combined_frames = max(
            1,
            round(
                (
                    assembly_plan.clips[0].start_seconds
                    + assembly_plan.clips[0].duration_seconds
                )
                * assembly_plan.fps
            )
            - round(
                assembly_plan.clips[0].start_seconds * assembly_plan.fps
            ),
        )
        for index in range(1, len(video_labels)):
            direction = directions[assembly_plan.clips[index].scene_id]
            next_label = f"[vpro{index}]"
            scene_frames = max(
                1,
                round(
                    (
                        assembly_plan.clips[index].start_seconds
                        + assembly_plan.clips[index].duration_seconds
                    )
                    * assembly_plan.fps
                )
                - round(
                    assembly_plan.clips[index].start_seconds
                    * assembly_plan.fps
                ),
            )
            if direction.incoming_transition == "fade":
                transition_frames = max(
                    1,
                    round(
                        direction.transition_duration_seconds
                        * assembly_plan.fps
                    ),
                )
                transition_duration = transition_frames / assembly_plan.fps
                offset = (combined_frames - transition_frames) / assembly_plan.fps
                filters.append(
                    f"{combined_label}{video_labels[index]}"
                    f"xfade=transition=fade:duration={transition_duration:.6f}:"
                    f"offset={offset:.6f}{next_label}"
                )
                combined_frames += scene_frames - transition_frames
            else:
                filters.append(
                    f"{combined_label}{video_labels[index]}"
                    f"concat=n=2:v=1:a=0{next_label}"
                )
                combined_frames += scene_frames
            combined_label = next_label

        for direction in pro_edit_plan.scenes:
            if not direction.overlay_text:
                continue
            start = direction.start_seconds
            end = start + direction.duration_seconds
            x_position, y_position = self._overlay_position(
                direction.overlay_position,
            )
            text = self._escape_drawtext(direction.overlay_text)
            font_file = self._pro_font_file()
            next_label = f"[vtext{len(filters)}]"
            filters.append(
                f"{combined_label}drawtext=fontfile='{font_file}':"
                f"text='{text}':"
                f"fontcolor=white:fontsize=48:box=1:"
                f"boxcolor=black@0.55:boxborderw=18:"
                f"x={x_position}:y={y_position}:"
                f"enable='between(t\\,{start:.3f}\\,{end:.3f})'{next_label}"
            )
            combined_label = next_label

        filters.append(f"{combined_label}format=yuv420p[vout]")
        filters.extend(
            self._build_pro_audio_filters(
                pro_edit_plan,
                audio_input_index=(
                    len(assembly_plan.clips)
                    if audio_input_index is None
                    else audio_input_index
                ),
                first_sound_effect_input_index=(
                    len(assembly_plan.clips) + 1
                    if first_sound_effect_input_index is None
                    else first_sound_effect_input_index
                ),
            )
        )

        return ";\n".join(
            filters
        ) + ";\n"

    @staticmethod
    def _escape_drawtext(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace(":", "\\:")
            .replace(",", "\\,")
            .replace("%", "\\%")
            .replace("[", "\\[")
            .replace("]", "\\]")
        )

    @staticmethod
    def _pro_font_file() -> str:
        configured = os.getenv("RITZZ_FONT_PATH")
        candidates = [
            Path(configured) if configured else None,
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ]
        font_file = next(
            (candidate for candidate in candidates if candidate and candidate.is_file()),
            None,
        )
        if font_file is None:
            raise FileNotFoundError(
                "Pro text overlays require a readable font file. Set "
                "RITZZ_FONT_PATH to the approved render font."
            )
        return font_file.resolve().as_posix().replace(":", "\\:")

    @staticmethod
    def _overlay_position(
        position: str,
    ) -> tuple[str, str]:
        vertical, _, horizontal = position.partition("_")
        x = {
            "left": "80",
            "center": "(w-text_w)/2",
            "right": "w-text_w-80",
        }[horizontal]
        y = {
            "top": "80",
            "middle": "(h-text_h)/2",
            "lower": "h-text_h-80",
        }[vertical]
        return x, y

    def _build_pro_audio_filters(
        self,
        plan: ProEditPlan,
        *,
        audio_input_index: int,
        first_sound_effect_input_index: int,
    ) -> list[str]:
        filters: list[str] = []
        narration_label = "[pro_narration]"
        filters.append(
            f"[{audio_input_index}:a:0]"
            "aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo"
            f"{narration_label}"
        )
        audio_labels = [narration_label]
        for index, event in enumerate(plan.sound_effects):
            input_index = first_sound_effect_input_index + index
            output_label = f"[pro_sfx{index}]"
            delay_milliseconds = round(event.start_seconds * 1000)
            filters.append(
                f"[{input_index}:a:0]"
                "aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,"
                f"volume={event.volume:.3f},"
                f"adelay={delay_milliseconds}:all=1"
                f"{output_label}"
            )
            audio_labels.append(output_label)

        filters.append(
            f"{''.join(audio_labels)}"
            f"amix=inputs={len(audio_labels)}:duration=first:"
            f"dropout_transition=0:normalize=0,"
            f"{self.build_audio_filter()}[aout]"
        )
        return filters

    @staticmethod
    def _validate_pro_edit_plan(
        assembly_plan: VideoAssemblyPlan,
        plan: ProEditPlan,
    ) -> None:
        if plan.topic != assembly_plan.topic:
            raise ValueError("Pro edit plan topic does not match the render timeline.")
        if abs(
            plan.total_duration_seconds - assembly_plan.total_duration_seconds
        ) > FFmpegVideoRenderer.DURATION_TOLERANCE_SECONDS:
            raise ValueError("Pro edit plan duration does not match the render timeline.")
        if len(plan.scenes) != len(assembly_plan.clips):
            raise ValueError("Pro edit plan scene count does not match the render timeline.")
        for direction, clip in zip(plan.scenes, assembly_plan.clips, strict=True):
            if (
                direction.scene_id != clip.scene_id
                or abs(direction.start_seconds - clip.start_seconds) > 0.01
                or abs(direction.duration_seconds - clip.duration_seconds) > 0.01
            ):
                raise ValueError(
                    f"Pro edit direction does not match the timeline for {clip.scene_id}."
                )
            if (
                direction.incoming_transition == "fade"
                and direction.transition_duration_seconds <= 0
            ):
                raise ValueError(
                    f"Fade transition for {clip.scene_id} requires a positive duration."
                )

    # -----------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------

    @staticmethod
    def _validate_plans(
        assembly_plan: VideoAssemblyPlan,
        motion_plan: VideoMotionPlan,
    ) -> None:
        """
        Validate that the assembly and motion plans
        represent exactly the same timeline.
        """

        if assembly_plan.topic != motion_plan.topic:
            raise ValueError(
                "Assembly plan topic does not match "
                "motion plan topic."
            )

        if len(
            assembly_plan.clips
        ) != len(
            motion_plan.instructions
        ):
            raise ValueError(
                "Assembly clip count does not match "
                "motion instruction count."
            )

        if (
            assembly_plan.width
            != motion_plan.width
        ):
            raise ValueError(
                "Assembly width does not match "
                "motion plan width."
            )

        if (
            assembly_plan.height
            != motion_plan.height
        ):
            raise ValueError(
                "Assembly height does not match "
                "motion plan height."
            )

        if (
            assembly_plan.fps
            != motion_plan.fps
        ):
            raise ValueError(
                "Assembly FPS does not match "
                "motion plan FPS."
            )

        if abs(
            assembly_plan.total_duration_seconds
            - motion_plan.total_duration_seconds
        ) > 0.01:
            raise ValueError(
                "Assembly duration does not match "
                "motion plan duration."
            )

        for index, (
            clip,
            instruction,
        ) in enumerate(
            zip(
                assembly_plan.clips,
                motion_plan.instructions,
            )
        ):
            if (
                clip.scene_id
                != instruction.scene_id
            ):
                raise ValueError(
                    "Scene ordering mismatch "
                    f"at index {index}."
                )

            if abs(
                clip.start_seconds
                - instruction.start_seconds
            ) > 0.01:
                raise ValueError(
                    f"{clip.scene_id} start time does not "
                    "match motion plan."
                )

            if abs(
                clip.duration_seconds
                - instruction.duration_seconds
            ) > 0.01:
                raise ValueError(
                    f"{clip.scene_id} duration does not "
                    "match motion plan."
                )

    @staticmethod
    def _validate_image(
        image_path: Path,
    ) -> None:
        """
        Validate that an image exists and is non-empty.
        """

        if not image_path.exists():
            raise FileNotFoundError(
                f"Image file not found: {image_path}"
            )

        if not image_path.is_file():
            raise ValueError(
                f"Image path is not a file: {image_path}"
            )

        if image_path.stat().st_size <= 0:
            raise ValueError(
                f"Image file is empty: {image_path}"
            )

    @staticmethod
    def _get_audio_from_plan(
        assembly_plan: VideoAssemblyPlan,
    ) -> Path:
        """
        Get the audio file configured in the assembly plan.
        """

        if not assembly_plan.audio_path:
            raise ValueError(
                "No audio file was supplied and the "
                "assembly plan does not contain an audio path."
            )

        return Path(
            assembly_plan.audio_path
        )

    # -----------------------------------------------------------------
    # FFprobe
    # -----------------------------------------------------------------

    def _probe_media(
        self,
        media_file: str | Path,
    ) -> dict[str, Any]:
        """
        Probe a media file using ffprobe.
        """

        path = Path(
            media_file
        )

        command = [
            self.ffprobe_path,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ]

        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )

        if completed.returncode != 0:
            raise RuntimeError(
                "ffprobe failed for "
                f"{path}.\n{completed.stderr}"
            )

        try:
            data = json.loads(
                completed.stdout
            )
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                "ffprobe returned invalid JSON."
            ) from exc

        streams = data.get(
            "streams",
            [],
        )

        format_data = data.get(
            "format",
            {},
        )

        duration = float(
            format_data.get(
                "duration",
                0,
            )
        )

        video_stream = next(
            (
                stream
                for stream in streams
                if stream.get("codec_type")
                == "video"
            ),
            None,
        )

        audio_stream = next(
            (
                stream
                for stream in streams
                if stream.get("codec_type")
                == "audio"
            ),
            None,
        )

        width = int(
            video_stream.get(
                "width",
                0,
            )
        ) if video_stream else 0

        height = int(
            video_stream.get(
                "height",
                0,
            )
        ) if video_stream else 0

        fps = 0.0

        if video_stream:
            fps_text = video_stream.get(
                "r_frame_rate",
                "0/1",
            )

            try:
                numerator, denominator = (
                    fps_text.split("/")
                )

                fps = (
                    float(numerator)
                    / float(denominator)
                )
            except (
                ValueError,
                ZeroDivisionError,
            ):
                fps = 0.0

        return {
            "duration_seconds": duration,
            "width": width,
            "height": height,
            "fps": fps,
            "video_codec_name": (
                video_stream.get("codec_name")
                if video_stream
                else None
            ),
            "video_bit_rate_bps": self._parse_probe_integer(
                video_stream.get("bit_rate")
                if video_stream
                else None
            ),
            "audio_duration_seconds": self._parse_probe_float(
                audio_stream.get("duration")
                if audio_stream
                else None
            ),
            "audio_channels": self._parse_probe_integer(
                audio_stream.get("channels")
                if audio_stream
                else None
            ),
            "has_video": (
                video_stream is not None
            ),
            "has_audio": (
                audio_stream is not None
            ),
        }

    def _validate_rendered_output(
        self,
        output_file: Path,
        assembly_plan: VideoAssemblyPlan,
    ) -> None:
        """
        Validate the completed MP4.
        """

        probe = self._probe_media(
            output_file
        )

        if not probe["has_video"]:
            raise ValueError(
                "Rendered output does not contain "
                "a video stream."
            )

        if not probe["has_audio"]:
            raise ValueError(
                "Rendered output does not contain "
                "an audio stream."
            )

        if probe["video_codec_name"] != "h264":
            raise ValueError(
                "Rendered video codec must be H.264; "
                f"received {probe['video_codec_name']}."
            )

        video_bit_rate = probe["video_bit_rate_bps"]
        minimum_bit_rate = int(
            self.video_bitrate_bps
            * (1 - self.VIDEO_BITRATE_TOLERANCE)
        )
        maximum_bit_rate = int(
            self.video_bitrate_bps
            * (1 + self.VIDEO_BITRATE_TOLERANCE)
        )
        if (
            video_bit_rate is None
            or not minimum_bit_rate <= video_bit_rate <= maximum_bit_rate
        ):
            raise ValueError(
                "Rendered video bitrate is outside the configured range "
                f"({minimum_bit_rate}–{maximum_bit_rate} bps): "
                f"{video_bit_rate}."
            )

        if probe["width"] != (
            assembly_plan.width
        ):
            raise ValueError(
                "Rendered video width does not match "
                "assembly plan."
            )

        if probe["height"] != (
            assembly_plan.height
        ):
            raise ValueError(
                "Rendered video height does not match "
                "assembly plan."
            )

        if abs(
            probe["fps"]
            - assembly_plan.fps
        ) > 0.1:
            raise ValueError(
                "Rendered video FPS does not match "
                "assembly plan."
            )

        if abs(
            probe["duration_seconds"]
            - assembly_plan.total_duration_seconds
        ) > self.DURATION_TOLERANCE_SECONDS:
            raise ValueError(
                "Rendered video duration does not match "
                "assembly plan."
            )

        audio_duration = probe["audio_duration_seconds"]
        if (
            audio_duration is not None
            and abs(audio_duration - probe["duration_seconds"])
            > self.DURATION_TOLERANCE_SECONDS
        ):
            raise ValueError(
                "Rendered audio and video stream durations do not match."
            )

    @staticmethod
    def _parse_probe_integer(value: object) -> int | None:
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @staticmethod
    def _parse_probe_float(value: object) -> float | None:
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None
