---
name: scene-annotations
description: "Review the finished scene images of a RITZZ video and write annotations.json (idea-phrase editorials, self-drawing arrows, pop-up zooms and face boxes) that the video-polish skill reads. Give it a folder path that holds the scene images (scene_001.png ...) and the FlowReady brief .txt; the annotations.json is written into that same folder. Use when asked to annotate scenes, create the annotations / editorial / arrow / pop-up JSON, or prepare input for polish --annotations."
---

# scene-annotations

Input: **one folder path** from the user. Everything is read from, and written to, that folder.

## 1. Find the inputs
- The brief: the single non-empty `*_FlowReady.txt` (or the only `.txt`) in the folder. If there are zero or several, stop and list them.
- Scene images: `scene_NNN.png|jpg|jpeg`, also with a Flow timestamp or 8-hex suffix such as `scene_012_20261204101530.png` (the scene number is the id; ignore `thumbnail.*`, `999_*`, `901`-`904` references).
- Read the brief's `#Storyboard` JSON: `scenes[].scene_id` and `scenes[].narration` are the only text you may quote. Keep `#Project ID` for the report.
- If the project's `synced_video_plan.json` is available (it is in the V2 project's `video` folder; ask the user for its path if it is not in the given folder), also pass it as `--plan` when validating: every scene id must be a clip in it, and `scene_count` must equal its clip count. This is what polish uses to turn a scene id into an exact time.
- Every image must have a matching scene id and vice versa; report any gap and continue with the scenes that have both.

## 2. Review each scene
View each image (batches of ~6 at a time are fine) next to its narration. Decide, per scene, zero or more items:

**editorial** (idea phrases and questions only)
- Write an editorial only for a question the narration asks or a key idea that carries the point ("Why keep a navy?", "No coastline", "Final and without appeal"): 2 to 6 words, never a single word. Numbers, dates, places, names and every item of an and/or list are added automatically while the video is polished: do NOT write those.
- `text`: real words from that scene's narration (you may add `?` or `!`, and capitalisation). Max 48 characters. `phrase`: the spoken words that trigger it, exactly as in the narration. Optional `zone` to keep it off the subject: `top-left top-center top-right left right center bottom-left bottom-right`.
- At most one per ~3 scenes, only where it adds meaning; skip scenes whose picture already says it.

**faces** (every scene)
- `faces` = a list of `[left, top, right, bottom]` boxes (fractions 0-1), one around each face or head that is visible (people, drawn characters, statues, animals with a clear face), a little looser than the face. Polish may put callout text anywhere in the scene except on these boxes. A scene with no faces gets `"faces": []`. Do this for every scene; it is what lets callouts use the whole picture.

**arrow** (draws itself toward something named)
- Only when the spoken thing is clearly visible and fairly small. `target` = `[x, y]` as fractions (0-1) of the image, on the thing itself (its centre or the most identifiable part). `from` = the side the arrow comes in from (`left right top bottom top-left top-right bottom-left bottom-right`), chosen so the tail lands on calm background, not on a face or text. `note` = one plain sentence saying what is pointed at.

**popup** (a framed zoom card of a small region)
- Only for something small (height 20% of the image or less and width under 30%: polish skips anything taller than 26% or wider than 30% because the card could not enlarge it; the validator warns), so the card enlarges it. Trace the object tightly. `region` = `[left, top, right, bottom]` fractions, a little looser than the object. `note` as above.

Rules: a scene may hold an idea-phrase editorial plus ONE arrow or pop-up, never two of the latter. Roughly one arrow/pop-up every 8-10 seconds of video at most. Never annotate to fill space: an empty scene is fine. If you are not sure where the object is, skip it. Coordinates are fractions of the whole image, measured from the top-left corner.

## 3. Write `annotations.json` into the folder
```json
{"version": 1, "scene_count": <number of storyboard scenes>,
 "scenes": {"scene_012": {"faces": [[0.10, 0.08, 0.24, 0.30]], "items": [
   {"type": "editorial", "text": "Why keep a navy?", "phrase": "keep a navy", "zone": "top-right"},
   {"type": "arrow", "phrase": "the harbour", "target": [0.62, 0.48], "from": "left", "note": "lighthouse on the cliff"}]},
  "scene_013": {"faces": []}}}
```
Every scene gets an entry (at least `faces`).

## 4. Validate and preview (always)
```
python ~/.claude/skills/video-polish/scripts/annotations.py validate "<folder>/annotations.json" --brief "<folder>/<brief>.txt" [--plan "<path>/synced_video_plan.json"]
python ~/.claude/skills/video-polish/scripts/annotations_preview.py "<folder>/annotations.json" "<folder>" "<folder>/annotations_preview.png"
```
Fix every error the validator prints (unknown scene, phrase not in the narration, text words not in the narration, bad coordinates or face boxes, arrow + pop-up in one scene) and re-run until it says OK. Then open `annotations_preview.png` and check each arrow tip and pop-up box sits on what its `note` says and each green box sits on a face; correct any that are off by moving the point/box, or delete the item.

## 5. Report
Tell the user: the folder, the brief used, scenes reviewed, counts of editorial phrases / arrows / pop-ups / face boxes, scenes skipped, the validator result, and the path of `annotations.json` and the preview image. Remind them it is used with `polish.py ... --annotations annotations.json` and that numbers, dates, places, names and lists are added by polish itself. Scene numbers are the storyboard scene ids. Polish reads `synced_video_plan.json` for their exact times (the GitHub polish workflow passes it automatically, and also uses `annotations.json` when it sits in the project folder); without the plan it falls back to detected image changes and stops if `scene_count` differs.
