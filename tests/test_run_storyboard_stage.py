import json
from pathlib import Path

import pytest

from modules.project.config import ProductionConfig
from scripts.run_storyboard_stage import (
    _apply_fast_pace_workflow_selection,
    build_audio_timed_storyboard,
)


def _write_project(
    project_directory: Path,
    *,
    narration: str = "First image. Second scene. Last image.",
    scene_narrations: list[str] | None = None,
) -> None:
    storyboard_directory = project_directory / "storyboard"
    voice_directory = project_directory / "voice"
    image_directory = project_directory / "images"
    storyboard_directory.mkdir(parents=True)
    voice_directory.mkdir()
    image_directory.mkdir()
    sections = scene_narrations or ["First image.", "Second scene.", "Last image."]
    scenes = [
        {
            "scene_id": f"scene_{index:03}",
            "narration": sentence,
            "visual_description": f"Visual description for scene {index}.",
            "image_prompt": f"Static image prompt for scene {index}.",
            "image_file": f"images/scene_{index:03}.png",
        }
        for index, sentence in enumerate(sections, start=1)
    ]
    (storyboard_directory / "storyboard_source.json").write_text(
        json.dumps(
            {
                "thumbnail_prompt": "A clean thumbnail prompt without rendered text.",
                "scenes": scenes,
            }
        ),
        encoding="utf-8",
    )
    (image_directory / "image_manifest.json").write_text(
        json.dumps([
            {
                "scene_id": scene["scene_id"],
                "status": "completed",
                "provider": "flow_mcp",
                "file_path": str(image_directory / Path(scene["image_file"]).name),
            }
            for scene in scenes
        ]),
        encoding="utf-8",
    )
    for scene in scenes:
        (image_directory / Path(scene["image_file"]).name).write_bytes(b"png")
    starts = [index * 0.1 for index in range(len(narration))]
    ends = [start + 0.1 for start in starts]
    (voice_directory / "narration_result.json").write_text(
        json.dumps(
            {
                "actual_duration_seconds": 5,
                "alignment": {
                    "characters": list(narration),
                    "character_start_times_seconds": starts,
                    "character_end_times_seconds": ends,
                },
            }
        ),
        encoding="utf-8",
    )


def _set_scene_start_times(
    project_directory: Path,
    *,
    second_scene_start: float,
    third_scene_start: float,
    audio_duration: float,
) -> None:
    narration_file = project_directory / "voice" / "narration_result.json"
    result = json.loads(narration_file.read_text(encoding="utf-8"))
    alignment = result["alignment"]
    characters = alignment["characters"]
    text = "".join(characters)
    anchors = [
        (0, 0.0),
        (text.index("Second scene."), second_scene_start),
        (text.index("Last image."), third_scene_start),
        (len(characters) - 1, audio_duration - 0.25),
    ]
    starts = []
    anchor_index = 0
    for character_index in range(len(characters)):
        while (
            anchor_index + 1 < len(anchors)
            and character_index > anchors[anchor_index + 1][0]
        ):
            anchor_index += 1
        left_index, left_time = anchors[anchor_index]
        right_index, right_time = anchors[
            min(anchor_index + 1, len(anchors) - 1)
        ]
        fraction = (
            0
            if right_index == left_index
            else (character_index - left_index) / (right_index - left_index)
        )
        starts.append(left_time + fraction * (right_time - left_time))
    alignment["character_start_times_seconds"] = starts
    alignment["character_end_times_seconds"] = [
        start + 0.001 for start in starts
    ]
    result["actual_duration_seconds"] = audio_duration
    narration_file.write_text(json.dumps(result), encoding="utf-8")


def _set_fragment_start_times(
    project_directory: Path,
    scene_start_times: list[float],
    audio_duration: float,
) -> None:
    source_file = project_directory / "storyboard" / "storyboard_source.json"
    source = json.loads(source_file.read_text(encoding="utf-8"))
    narration_file = project_directory / "voice" / "narration_result.json"
    result = json.loads(narration_file.read_text(encoding="utf-8"))
    alignment = result["alignment"]
    text = "".join(alignment["characters"])
    anchors = [(0, 0.0)]
    for scene, start_seconds in zip(
        source["scenes"], scene_start_times, strict=True
    ):
        anchors.append((text.index(scene["narration"].strip()), start_seconds))
    anchors.append((len(text) - 1, audio_duration - 0.25))
    anchors.sort()
    starts = []
    for character_index in range(len(text)):
        right_index = next(
            (
                index
                for index, (anchor_index, _) in enumerate(anchors)
                if anchor_index >= character_index
            ),
            len(anchors) - 1,
        )
        left_index, left_time = anchors[max(0, right_index - 1)]
        right_char_index, right_time = anchors[right_index]
        fraction = (
            0.0
            if right_char_index == left_index
            else (character_index - left_index)
            / (right_char_index - left_index)
        )
        starts.append(left_time + fraction * (right_time - left_time))
    alignment["character_start_times_seconds"] = starts
    alignment["character_end_times_seconds"] = [
        start + 0.001 for start in starts
    ]
    result["actual_duration_seconds"] = audio_duration
    narration_file.write_text(json.dumps(result), encoding="utf-8")


def test_times_supplied_scenes_to_character_alignment_with_static_hard_cuts(
    tmp_path,
):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=6.0,
        third_scene_start=12.0,
        audio_duration=17.5,
    )
    config = ProductionConfig(
        target_duration_seconds=60,
        minimum_duration_seconds=1,
        scene_minimum_duration_seconds=1,
        scene_maximum_duration_seconds=6,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "First image. Second scene. Last image.",
        config,
    )

    assert len(storyboard.scenes) == 3
    assert storyboard.scenes[0].start_seconds == 0
    assert storyboard.scenes[1].start_seconds > 0
    assert storyboard.scenes[-1].start_seconds + storyboard.scenes[-1].duration_seconds == 17.5
    assert all(scene.camera_motion == "static" for scene in storyboard.scenes)
    assert all(scene.transition == "cut" for scene in storyboard.scenes)
    assert all(scene.image_prompt.startswith("Static image prompt") for scene in storyboard.scenes)
    assert all(scene.duration_seconds >= 3.0 for scene in storyboard.scenes)
    assert all(scene.duration_seconds <= 6.0 for scene in storyboard.scenes)
    saved = json.loads(
        (project_directory / "storyboard" / "storyboard_audio_timed.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(saved["scenes"]) == 3


def test_groups_phrase_fragments_until_the_sentence_is_complete(tmp_path):
    project_directory = tmp_path / "project"
    _write_project(
        project_directory,
        narration="First image continues clearly. Last image.",
    )
    source_file = project_directory / "storyboard" / "storyboard_source.json"
    source = json.loads(source_file.read_text(encoding="utf-8"))
    source["scenes"][0]["narration"] = "First image continues"
    source["scenes"][1]["narration"] = " clearly."
    source["scenes"][2]["narration"] = " Last image."
    source_file.write_text(json.dumps(source), encoding="utf-8")
    _set_fragment_start_times(
        project_directory,
        [0.0, 3.0, 6.0],
        audio_duration=9.0,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "First image continues clearly. Last image.",
        ProductionConfig(
            target_duration_seconds=60,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=3,
            scene_maximum_duration_seconds=8,
        ),
    )

    assert [scene.scene_id for scene in storyboard.scenes] == [
        "scene_001",
        "scene_003",
    ]
    assert [scene.narration for scene in storyboard.scenes] == [
        "First image continues clearly.",
        "Last image.",
    ]
    assert [scene.duration_seconds for scene in storyboard.scenes] == pytest.approx(
        [6.0, 3.0]
    )
    assert [scene.timing_boundary for scene in storyboard.scenes] == [
        "audio_start",
        "sentence",
    ]


def test_preserves_source_scenes_when_sentence_grouping_is_impossible(tmp_path):
    project_directory = tmp_path / "project"
    narration = "First image. Second scene. Final frame."
    _write_project(project_directory, narration=narration)
    source_file = project_directory / "storyboard" / "storyboard_source.json"
    source = json.loads(source_file.read_text(encoding="utf-8"))
    source["scenes"][0]["narration"] = "First image. Second scene."
    source["scenes"][1]["narration"] = " Final"
    source["scenes"][2]["narration"] = " frame."
    source_file.write_text(json.dumps(source), encoding="utf-8")
    _set_fragment_start_times(
        project_directory,
        [0.0, 6.0, 8.0],
        audio_duration=12.0,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        narration,
        ProductionConfig(
            editing_style="fast_pace",
            target_duration_seconds=60,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=1,
            scene_maximum_duration_seconds=10,
        ),
    )

    assert [scene.narration for scene in storyboard.scenes] == [
        "First image. Second scene.",
        "Final",
        "frame.",
    ]
    assert [scene.duration_seconds for scene in storyboard.scenes] == pytest.approx(
        [6.0, 2.0, 4.0]
    )


def test_fast_pace_keeps_every_scene_when_normal_grouping_would_combine_them(
    tmp_path,
):
    project_directory = tmp_path / "project"
    sentence_fragments = []
    for sentence_index in range(34):
        words = [
            f"beat{sentence_index}word{word_index}"
            for word_index in range(10)
        ]
        sentence_fragments.extend(
            word + ("." if word_index == 9 else "")
            for word_index, word in enumerate(words)
        )
    sentence_fragments.append("Final.")
    narration = " ".join(sentence_fragments)
    _write_project(
        project_directory,
        narration=narration,
        scene_narrations=sentence_fragments,
    )
    _set_fragment_start_times(
        project_directory,
        [index * 0.5 for index in range(len(sentence_fragments))],
        audio_duration=170.5,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        narration,
        ProductionConfig(
            editing_style="fast_pace",
            target_duration_seconds=171,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=0,
            scene_maximum_duration_seconds=10,
        ),
    )

    assert len(storyboard.scenes) == 341
    assert storyboard.scenes[0].scene_id == "scene_001"
    assert storyboard.scenes[-1].scene_id == "scene_341"


def test_fast_pace_does_not_enforce_the_normal_maximum_hold(tmp_path):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=9.0,
        third_scene_start=11.0,
        audio_duration=15.0,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "First image. Second scene. Last image.",
        ProductionConfig(
            editing_style="fast_pace",
            target_duration_seconds=60,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=0,
            scene_maximum_duration_seconds=6,
        ),
    )

    assert [scene.duration_seconds for scene in storyboard.scenes] == pytest.approx(
        [9.0, 2.0, 4.0]
    )


def test_workflow_fast_pace_selection_overrides_default_project_style(monkeypatch):
    monkeypatch.setenv("RITZZ_EDITING_STYLE", "fast_pace")
    config = ProductionConfig(editing_style="hard_cut")

    updated = _apply_fast_pace_workflow_selection(config)

    assert updated.editing_style == "fast_pace"
    assert config.editing_style == "hard_cut"


@pytest.mark.parametrize("editing_style", ["hard_cut", "history", "pro"])
def test_workflow_selection_does_not_override_other_editing_styles(
    monkeypatch,
    editing_style,
):
    monkeypatch.setenv("RITZZ_EDITING_STYLE", editing_style)
    config = ProductionConfig(editing_style=editing_style)

    updated = _apply_fast_pace_workflow_selection(config)

    assert updated is config


@pytest.mark.parametrize("editing_style", ["hard_cut", "history", "pro"])
def test_grouping_failure_does_not_fallback_for_other_editing_styles(
    tmp_path,
    editing_style,
):
    project_directory = tmp_path / "project"
    narration = "First image. Second scene. Final frame."
    _write_project(project_directory, narration=narration)
    source_file = project_directory / "storyboard" / "storyboard_source.json"
    source = json.loads(source_file.read_text(encoding="utf-8"))
    source["scenes"][0]["narration"] = "First image. Second scene."
    source["scenes"][1]["narration"] = " Final"
    source["scenes"][2]["narration"] = " frame."
    source_file.write_text(json.dumps(source), encoding="utf-8")
    _set_fragment_start_times(
        project_directory,
        [0.0, 6.0, 8.0],
        audio_duration=12.0,
    )

    with pytest.raises(ValueError, match="groups 2 complete sentences"):
        build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            narration,
            ProductionConfig(
                editing_style=editing_style,
                target_duration_seconds=60,
                minimum_duration_seconds=1,
                scene_minimum_duration_seconds=1,
                scene_maximum_duration_seconds=10,
            ),
        )


def test_rejects_a_sentence_over_15_words_when_grouping_fragments(tmp_path):
    project_directory = tmp_path / "project"
    sentence = " ".join(f"word{index}" for index in range(1, 17)) + "."
    narration = f"{sentence} Final sentence."
    _write_project(project_directory, narration=narration)
    source_file = project_directory / "storyboard" / "storyboard_source.json"
    source = json.loads(source_file.read_text(encoding="utf-8"))
    source["scenes"][0]["narration"] = " ".join(
        f"word{index}" for index in range(1, 9)
    )
    source["scenes"][1]["narration"] = " " + " ".join(
        f"word{index}" for index in range(9, 17)
    ) + "."
    source["scenes"][2]["narration"] = " Final sentence."
    source_file.write_text(json.dumps(source), encoding="utf-8")
    _set_fragment_start_times(project_directory, [0.0, 3.0, 6.0], 9.0)

    with pytest.raises(
        ValueError,
        match="sentence has 16 words; the maximum is 15",
    ):
        build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            narration,
            ProductionConfig(
                target_duration_seconds=60,
                minimum_duration_seconds=1,
                scene_minimum_duration_seconds=3,
                scene_maximum_duration_seconds=8,
            ),
        )


def test_combines_only_a_pair_of_one_word_sentences_for_a_short_hold(tmp_path):
    project_directory = tmp_path / "project"
    _write_project(project_directory, narration="Go. Now. Last image.")
    source_file = project_directory / "storyboard" / "storyboard_source.json"
    source = json.loads(source_file.read_text(encoding="utf-8"))
    source["scenes"][0]["narration"] = "Go."
    source["scenes"][1]["narration"] = " Now."
    source["scenes"][2]["narration"] = " Last image."
    source_file.write_text(json.dumps(source), encoding="utf-8")
    _set_fragment_start_times(
        project_directory,
        [0.0, 0.2, 2.5],
        audio_duration=5.5,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "Go. Now. Last image.",
        ProductionConfig(
            target_duration_seconds=60,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=3,
            scene_maximum_duration_seconds=8,
        ),
    )

    assert [scene.narration for scene in storyboard.scenes] == [
        "Go. Now.",
        "Last image.",
    ]
    assert [scene.duration_seconds for scene in storyboard.scenes] == pytest.approx(
        [2.5, 3.0]
    )


def test_keeps_short_positive_sentence_holds_separate(tmp_path):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=2.0,
        third_scene_start=4.0,
        audio_duration=7.5,
    )

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "First image. Second scene. Last image.",
        ProductionConfig(
            target_duration_seconds=60,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=3,
            scene_maximum_duration_seconds=8,
        )
    )

    assert [scene.narration for scene in storyboard.scenes] == [
        "First image.",
        "Second scene.",
        "Last image.",
    ]
    assert [scene.duration_seconds for scene in storyboard.scenes] == pytest.approx(
        [2.0, 2.0, 3.5]
    )


@pytest.mark.parametrize(
    ("second_scene_start", "third_scene_start", "accepted"),
    [
        (6.0, 12.0, True),
        (6.001, 12.1, False),
    ],
)
def test_enforces_the_exact_scene_maximum(
    tmp_path,
    second_scene_start,
    third_scene_start,
    accepted,
):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=second_scene_start,
        third_scene_start=third_scene_start,
        audio_duration=17.5,
    )
    config = ProductionConfig(
        target_duration_seconds=60,
        minimum_duration_seconds=1,
        scene_minimum_duration_seconds=1,
        scene_maximum_duration_seconds=6,
    )

    if accepted:
        storyboard = build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            "First image. Second scene. Last image.",
            config,
        )
        assert storyboard.scenes[0].duration_seconds == pytest.approx(6.0)
    else:
        with pytest.raises(
            ValueError,
            match="above the configured 6.000s maximum",
        ):
            build_audio_timed_storyboard(
                project_directory,
                "Supplied topic",
                "First image. Second scene. Last image.",
                config,
            )


def test_updates_resumed_creative_package_to_positive_hold_and_ten_second_maximum(
    tmp_path,
):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=9.091,
        third_scene_start=18.2,
        audio_duration=27.5,
    )
    (project_directory / "topic_selection.json").write_text(
        json.dumps({"source": "creative_package"}),
        encoding="utf-8",
    )
    config = ProductionConfig(
        target_duration_seconds=60,
        minimum_duration_seconds=1,
        scene_minimum_duration_seconds=1,
        scene_maximum_duration_seconds=6.6,
    )
    config_file = project_directory / "production_config.json"
    config_file.write_text(config.model_dump_json(), encoding="utf-8")

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "First image. Second scene. Last image.",
        config,
    )

    assert storyboard.scenes[0].duration_seconds == pytest.approx(9.091)
    updated_config = json.loads(config_file.read_text(encoding="utf-8"))
    assert updated_config["scene_maximum_duration_seconds"] == pytest.approx(10.0)
    assert updated_config["scene_minimum_duration_seconds"] == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("second_scene_start", "third_scene_start", "audio_duration", "accepted"),
    [
        (10.0, 20.0, 30.0, True),
        (10.001, 20.1, 30.0, False),
    ],
)
def test_enforces_ten_second_limit_for_resumed_creative_package(
    tmp_path,
    second_scene_start,
    third_scene_start,
    audio_duration,
    accepted,
):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=second_scene_start,
        third_scene_start=third_scene_start,
        audio_duration=audio_duration,
    )
    (project_directory / "topic_selection.json").write_text(
        json.dumps({"source": "creative_package"}),
        encoding="utf-8",
    )
    config = ProductionConfig(
        target_duration_seconds=60,
        minimum_duration_seconds=1,
        scene_minimum_duration_seconds=1,
        scene_maximum_duration_seconds=6.6,
    )

    if accepted:
        storyboard = build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            "First image. Second scene. Last image.",
            config,
        )
        assert storyboard.scenes[0].duration_seconds == pytest.approx(10.0)
    else:
        with pytest.raises(
            ValueError,
            match="above the configured 10.000s maximum",
        ):
            build_audio_timed_storyboard(
                project_directory,
                "Supplied topic",
                "First image. Second scene. Last image.",
                config,
            )


@pytest.mark.parametrize(
    ("first_scene_duration", "accepted"),
    [
        (1.999, True),
        (0.25, True),
        (0.0, False),
    ],
)
def test_creative_package_allows_any_positive_audio_aligned_scene_hold(
    tmp_path,
    first_scene_duration,
    accepted,
):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=first_scene_duration,
        third_scene_start=6.0,
        audio_duration=9.0,
    )
    (project_directory / "topic_selection.json").write_text(
        json.dumps({"source": "creative_package"}),
        encoding="utf-8",
    )
    config = ProductionConfig(
        target_duration_seconds=60,
        minimum_duration_seconds=1,
        scene_minimum_duration_seconds=3.0,
        scene_maximum_duration_seconds=8.0,
    )

    if accepted:
        storyboard = build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            "First image. Second scene. Last image.",
            config,
        )
        assert storyboard.scenes[0].duration_seconds == pytest.approx(
            first_scene_duration
        )
    else:
        with pytest.raises(
            ValueError,
            match="non-positive hold",
        ):
            build_audio_timed_storyboard(
                project_directory,
                "Supplied topic",
                "First image. Second scene. Last image.",
                config,
            )


def test_accepts_absolute_manifest_image_paths_for_relative_project_directory(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(tmp_path)
    project_directory = Path("projects") / "project"
    _write_project(project_directory)
    _set_scene_start_times(
        project_directory,
        second_scene_start=6.0,
        third_scene_start=12.0,
        audio_duration=17.5,
    )
    manifest_file = project_directory / "images" / "image_manifest.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    for asset in manifest:
        asset["file_path"] = str(
            (project_directory / "images" / f"{asset['scene_id']}.png").resolve()
        )
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")

    storyboard = build_audio_timed_storyboard(
        project_directory,
        "Supplied topic",
        "First image. Second scene. Last image.",
        ProductionConfig(
            target_duration_seconds=60,
            minimum_duration_seconds=1,
            scene_minimum_duration_seconds=1,
            scene_maximum_duration_seconds=6,
        ),
    )

    assert len(storyboard.scenes) == 3
    assert [scene.narration for scene in storyboard.scenes] == [
        "First image.",
        "Second scene.",
        "Last image.",
    ]


def test_rejects_missing_or_mismatched_flow_image_manifest(tmp_path):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    manifest_file = project_directory / "images" / "image_manifest.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    manifest.pop()
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="does not match the storyboard"):
        build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            "First image. Second scene. Last image.",
            ProductionConfig(
                target_duration_seconds=60,
                minimum_duration_seconds=1,
                scene_minimum_duration_seconds=1,
                scene_maximum_duration_seconds=6,
            ),
        )


def test_rejects_storyboard_not_covering_the_exact_script(tmp_path):
    project_directory = tmp_path / "project"
    _write_project(project_directory)
    source = project_directory / "storyboard" / "storyboard_source.json"
    storyboard = json.loads(source.read_text(encoding="utf-8"))
    storyboard["scenes"][1]["narration"] = "Different narration."
    source.write_text(json.dumps(storyboard), encoding="utf-8")

    with pytest.raises(ValueError, match="Could not match storyboard narration"):
        build_audio_timed_storyboard(
            project_directory,
            "Supplied topic",
            "First image. Second scene. Last image.",
            ProductionConfig(
                target_duration_seconds=60,
                minimum_duration_seconds=1,
                scene_minimum_duration_seconds=1,
                scene_maximum_duration_seconds=6,
            ),
        )
