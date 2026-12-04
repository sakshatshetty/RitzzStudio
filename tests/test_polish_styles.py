import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("cv2")
pytest.importorskip("PIL")
SCRIPTS = Path("tools/video_polish/scripts").resolve()
sys.path.insert(0, str(SCRIPTS))

import events as EV  # noqa: E402
import handwriting as HW  # noqa: E402
import subtitles as SB  # noqa: E402


def _words(text, step=0.4):
    out, t = [], 0.0
    for word in text.split():
        out.append({"word": word, "start": round(t, 2), "end": round(t + 0.3, 2)})
        t += step
    return out


@pytest.mark.parametrize("style", ["v1", "v2", "v3", "v4"])
def test_every_editorial_style_renders_uppercase_text_with_a_box(style):
    editorial = HW.Editorial("first impressions", style, 120, 1000, seed=1)
    rgb, alpha = editorial.render(0.8, 3.0)

    assert editorial.text == "FIRST IMPRESSIONS"
    assert editorial.box[0] > 0 and editorial.box[1] > 0
    assert rgb.shape == (editorial.h, editorial.w, 3) and alpha.shape == (editorial.h, editorial.w)
    assert float(alpha.max()) > 0.5


def test_long_editorial_wraps_to_fit_the_width_budget():
    wide = HW.Editorial("physical health complaints", "v4", 160, 600, wrap=False)
    assert wide.box[0] <= 600 + 80


def test_numbers_and_comma_split_numbers_are_detected():
    words = _words("In 2022 researchers surveyed about 1,100 adults")
    texts = [e["text"] for e in EV.extract(words, min_gap=0.1)]
    assert "2022" in texts and "1,100" in texts


def test_every_list_item_gets_its_own_callout_in_spoken_order():
    words = _words("You scroll past a puppy video, a wedding photo, and a friend's beach trip.")
    items = EV.extract_lists(words)
    assert [i["text"] for i in items] == ["puppy video", "wedding photo", "friend's beach trip"]
    assert items == sorted(items, key=lambda i: i["t0"])
    assert all(i["show_until"] > i["t0"] for i in items)


def test_non_lists_are_not_treated_as_lists():
    assert EV.extract_lists(_words("Again and again, the same lopsided pattern showed up.")) == []
    assert EV.extract_lists(_words("When good and bad mix, the result often feels worse.")) == []


def test_three_consecutive_scenes_without_an_editorial_are_reported():
    scenes = [(0, 5), (5, 10), (10, 15), (15, 20), (20, 25), (25, 30)]
    assert EV.uncovered_runs(scenes, [2.0], 3) == [3]
    assert EV.uncovered_runs(scenes, [2.0, 12.0, 22.0], 3) == []


@pytest.mark.parametrize("style", ["v1", "v2", "v3", "v4"])
def test_every_subtitle_style_draws_words_as_spoken(style):
    import numpy as np

    words = _words("They looked at feedback relationships and everyday emotions today")
    chunks = SB.chunk(words)
    subs = SB.make_subs(style, chunks, words, 1280, 720)
    blank = np.full((720, 1280, 3), 235, np.uint8)
    frame = blank.copy()
    subs.apply(frame, 1.0)

    assert (frame != blank).any()
    frame_before = blank.copy()
    subs.apply(frame_before, 100.0)    # nothing is spoken then
    assert (frame_before == blank).all()


def test_word_styles_reveal_more_words_over_time():
    import numpy as np

    words = _words("one two three")
    chunks = SB.chunk(words)
    subs = SB.make_subs("v3", chunks, words, 1280, 720)
    early, late = np.full((720, 1280, 3), 235, np.uint8), np.full((720, 1280, 3), 235, np.uint8)
    subs.apply(early, 0.05)
    subs.apply(late, 0.95)
    assert (late.max(axis=2) > 250).sum() > (early.max(axis=2) > 250).sum()   # more text (white/green glyphs) is on screen later


def test_popup_triggers_only_on_concrete_objects():
    import popups as PU
    words = _words("Then the lighthouse appeared and the unmistakable ships vanished quickly")
    assert [c[2] for c in PU.candidates(words, 0, 60)] == ["lighthouse", "ships"]


def test_popup_spotlights_a_small_object_and_animates():
    import numpy as np, popups as PU
    fr = np.full((540, 960, 3), 235, np.uint8); fr[150:260, 600:700] = (40, 90, 200)
    kind, mask, box = PU.find_object(fr)
    assert kind == "zoom" and box[2] >= 100
    pu = PU.Popup(fr, kind, mask, box)
    _, a0 = pu.render(0.02, 2.4); _, a1 = pu.render(1.0, 2.4); _, a2 = pu.render(2.39, 2.4)
    assert a1.max() > 0.9 and a0.sum() < a1.sum() and a2.sum() < a1.sum()
