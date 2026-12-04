import sys
from pathlib import Path

import pytest

pytest.importorskip("cv2")
SCRIPTS = Path("tools/video_polish/scripts").resolve()
sys.path.insert(0, str(SCRIPTS))

import numpy as np  # noqa: E402
import annotations as AN  # noqa: E402
import overlays as OV  # noqa: E402

NAR = {"scene_001": "Julius Caesar crossed the river near the old harbour in 49 BC.", "scene_002": "Then he saw a brass key."}


def good():
    return {"version": 1, "scenes": {"scene_001": {"items": [
        {"type": "editorial", "text": "Julius Caesar?", "phrase": "Julius Caesar", "zone": "top-right"},
        {"type": "arrow", "phrase": "the old harbour", "target": [0.6, 0.5], "from": "left", "note": "lighthouse"}]},
        "scene_002": {"items": [{"type": "popup", "phrase": "brass key", "region": [0.1, 0.5, 0.2, 0.6], "note": "key"}]}}}


def test_valid_file_passes():
    errs, _ = AN.validate(good(), NAR)
    assert errs == []


def test_text_must_come_from_the_narration_and_phrase_must_exist():
    d = good(); d["scenes"]["scene_001"]["items"][0]["text"] = "Napoleon?"
    d["scenes"]["scene_002"]["items"][0]["phrase"] = "golden crown"
    errs, _ = AN.validate(d, NAR)
    assert any("Napoleon".lower() in e for e in errs) and any("golden crown" in e for e in errs)


def test_arrow_and_popup_cannot_share_a_scene_and_numbers_may_be_digits():
    d = good(); d["scenes"]["scene_001"]["items"].append({"type": "popup", "phrase": "the river", "region": [0.1, 0.1, 0.2, 0.2], "note": "x"})
    d["scenes"]["scene_001"]["items"].append({"type": "editorial", "text": "49 BC", "phrase": "49 BC"})
    errs, _ = AN.validate(d, NAR)
    assert any("not both" in e for e in errs) and not any("49" in e for e in errs)


def test_bad_coordinates_and_unknown_scene_are_rejected():
    d = good(); d["scenes"]["scene_001"]["items"][1]["target"] = [1.4, 0.5]; d["scenes"]["scene_009"] = {"items": []}
    errs, _ = AN.validate(d, NAR)
    assert any("target" in e for e in errs) and any("scene_009" in e for e in errs)


def test_find_phrase_is_limited_to_the_scene_window():
    words = [{"word": w, "start": i*0.4, "end": i*0.4+0.3} for i, w in enumerate("the key the key".split())]
    assert AN.find_phrase(words, "the key", 0.0, 0.7) == (0.0, pytest.approx(0.7))
    assert AN.find_phrase(words, "the key", 0.7, 3.0)[0] == pytest.approx(0.8)
    assert AN.find_phrase(words, "key the", 0.0, 0.7) is None


def test_arrow_draws_itself_then_fades():
    ar = OV.Arrow((600, 300), OV.DIRS["left"], 190, 864)
    _, a_early = ar.render(0.1, 2.4); _, a_mid = ar.render(1.2, 2.4); _, a_end = ar.render(2.39, 2.4)
    assert a_early.sum() < a_mid.sum() and a_end.sum() < a_mid.sum() and a_mid.max() > 0.9


def test_choose_direction_avoids_busy_side_and_frame_edge():
    mask = np.zeros((90, 160), bool); mask[:, :60] = True   # left third is busy
    name, _ = OV.choose_direction(mask, (800, 400), 190, 1600, 900, prefer="right")
    assert name == "right"
    name2, _ = OV.choose_direction(mask, (60, 400), 190, 1600, 900, prefer="left")
    assert name2 != "left"


def test_zoom_card_pops_in_and_out():
    fr = np.full((540, 960, 3), 200, np.uint8); fr[200:260, 400:480] = (40, 90, 200)
    card = OV.ZoomCard(fr, (400, 200, 80, 60))
    _, a0 = card.render(0.02, 2.4); _, a1 = card.render(1.0, 2.4); _, a2 = card.render(2.39, 2.4)
    assert a1.max() > 0.9 and a0.sum() < a1.sum() and a2.sum() < a1.sum()


def test_validator_checks_scene_ids_against_the_plan(tmp_path):
    import json, subprocess
    plan = {"clips": [{"scene_id": "scene_001"}, {"scene_id": "scene_002"}]}
    ann = {"version": 1, "scene_count": 2, "scenes": {"scene_003": {"items": []}}}
    (tmp_path / "plan.json").write_text(json.dumps(plan)); (tmp_path / "ann.json").write_text(json.dumps(ann))
    r = subprocess.run([sys.executable, str(SCRIPTS / "annotations.py"), "validate", str(tmp_path / "ann.json"), "--plan", str(tmp_path / "plan.json")], capture_output=True, text=True)
    assert r.returncode == 1 and "scene_003: not a scene in the plan" in r.stdout
