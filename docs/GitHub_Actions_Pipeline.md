# GitHub Actions Pipeline

Normal production uses a human-created creative package and starts from the
GitHub Actions web interface. Claude prepares the script and storyboard
handoff; Gemini fills all scene prompts and provides four character-reference
prompts. Images are generated manually in Flow Agent in gated batches of 10,
with the thumbnail as a separate final batch. Flow MCP is used afterward only
to match saved prompts and rename scene tiles; images are downloaded manually.
The PowerShell package builder validates and releases the approved assets.
GitHub Actions then generates only the narration, aligns the supplied
storyboard to the real narration timestamps, renders and technically checks
the video, and publishes review artifacts. After the repository owner reviews
the video and manually dispatches the approval workflow, it packages the
approved inputs and uploads privately to YouTube.

## Primary workflow: Flow creative package

Workflow file: `.github/workflows/ritzz-creative-production.yml`

### Prepare and release the input

1. Use the current master prompt at
   `D:\AIStudio\Projects\Ritzz\Default\Ritzz_4_Master_Prompts\Ritzz_Single_Topic_Content_Master_Prompt_v2.txt`.
   Claude creates the script and storyboard handoff; Gemini returns the
   complete final brief with four character references and every scene prompt.
   Do not use the legacy one-stage prompt in `prompts/flow` for new projects.
2. Open a dedicated Flow project for the video. In Flow Agent, generate only
   the four reference images first, titled `901`–`904`, and use them as
   references for each scene batch. Generate scenes in batches of exactly 10
   (the last may be smaller); wait until the queue is empty and every image is
   saved before continuing. Retry only failed slots. Generate the thumbnail
   separately after all scenes, titled `999`. Use raw global numbers as scene
   titles. Do not use MCP to generate, retry, or download images.
3. After all images exist, run
   `Generate RITZZ Images.cmd --rename-only` from the Flow MCP folder. It reads
   saved prompts, matches and renames scene tiles, and does not generate or
   download images. Manually download the scene images and thumbnail into a
   clean creative-package input folder; do not include the four reference
   images. Keep the final `_FlowReady.txt` brief with the staged inputs.
4. Review the downloaded images and thumbnail, then run `creative_package.bat`
   with the input folder path, for example:

   ```powershell
   .\creative_package.bat "projects\flow_staging\<generated-run-folder>"
   ```

   If you double-click the batch file without an argument, it asks for the
   staging folder path.
   The builder asks for the project ID and verifies that it matches the brief;
   a blank response stops before packaging. This step is separate from image
   generation so you can review before packaging or publishing. The script checks the supplied
   title, description, tag character count, script duration, storyboard
   coverage/order, thumbnail, and exact scene-image count; it converts scene
   images to 1536×864 PNG and the thumbnail to 1280×720 PNG. Timestamp suffixes
   on Flow downloads (for example, `scene_001_YYYYMMDDhhmmss.jpg` and
   `999_thumbnail_YYYYMMDDhhmmss.jpg`) are ignored for matching. The builder
   maps scenes by their numeric IDs, requires a complete ordered sequence, and
   renames files in the staging folder to `scene_NNN.jpg` and
   `999_thumbnail.jpg` (preserving image contents and extensions). It then
   writes renderer-ready `images/scene_NNN.png` files plus the project's named
   thumbnail PNG. Already-normalized names are left unchanged. It writes the
   project's files, creates `creative-package.zip`, validates it with the same
   Python importer used by Actions, and creates a GitHub release whose tag is
   exactly the project ID. The asset name is `creative-package.zip`.

Creative-package scripts are checked against 170 spoken words per minute
(1,530 words for a nine-minute minimum). Each scene maps to one complete
sentence, with only a pair of adjacent one-word sentences allowed to share a
scene. Sentences may be shorter than 10 words but may not exceed 15 words.
The storyboard stage aligns cuts to actual narration timestamps. There is no
minimum image hold duration: every audio-aligned hold must be positive and no
longer than 10 seconds. When the supplied storyboard cannot follow sentence
boundaries within the maximum timing limit, the stage stops and asks for
revision instead of cutting through a sentence. Resumed creative packages are
updated to the same timing policy when the storyboard stage is rerun.
The former 200-scene and 249-scene limits are removed. Scene count is not capped
by the ZIP member count; package size remains subject to the 1 GiB archive and
expanded-size safeguards.

The Windows launchers and scripts are versioned in the repository:
`creative_package.bat`, `creative_work.bat` / `creative_work.ps1`,
`delete_workflow.bat` / `delete_workflow.ps1`, and
`new_ritzz_project.bat` / `New-RitzzProject.ps1`. They default to the sibling
`Projects\Ritzz` output directory when this repository is checked out under
`D:\AIStudio`; the PowerShell scripts also accept explicit root parameters for
another checkout. `projects/flow_staging` is ignored by Git so generated briefs
and images stay local.

To remove one project's local folder, GitHub release/tag, and matching Actions
runs/artifacts, run `delete_workflow.bat <PROJECT_ID>`. The script asks for the
exact confirmation phrase before deletion; `-WhatIf` can be passed to inspect
the targets without deleting them.

The rename-only launcher requires a final Flow-ready brief and saved prompts in
the open Flow project. Use a dedicated project to avoid unrelated tiles.
Download scene files with their global scene numbers in the filename and name
the thumbnail `thumbnail` while preserving its actual extension (for example,
`thumbnail.jpg`). The creative-package step converts them to
`images/scene_001.png` and the required `thumbnail.png` output. Scene filenames
may include a trailing 14-digit timestamp or an 8-character hexadecimal Flow
image ID (for example, `scene_001_2b39ea0e.jpg`); the package builder
normalizes them to the storyboard scene IDs. It checks file integrity and
dimensions but does not claim visual content is correct.

### Run, review, and upload

In **Actions → RITZZ Creative Package Production → Run workflow**, select
`mode=NEW` and enter the project ID in `creative_package_release_tag`. The
workflow validates the ZIP before making a paid voice API call. No OpenAI,
Replicate, research, storyboard-planning, image-generation, or thumbnail-
generation API is called in Actions.

The supplied script is narrated with the configured RITZZ ElevenLabs voice
(`eleven_v4_turbo`, speed `0.92`, stability `0.75`, similarity boost
`0.75`, style exaggeration `0`, speaker boost enabled). Scene starts are mapped
to actual ElevenLabs character timestamps. The workflow validates scene/image
coverage, uses static stills and hard cuts, then renders and runs technical
video QA. A technical failure blocks approval. The rendered video is the human
check for image/narration relevance and image quality.

When dispatching a production workflow, choose **Hard cut** (the default) to
keep the current edit, or **History** to add alternating slow zoom-ins and
zoom-outs only to scenes with at least 12 narration words. Other scenes remain
static, and all scene changes remain hard cuts. These two modes do not download
or use the Pro sound-effects library.

Choose **Fast_pace** to hard-cut to every storyboard scene at the first spoken
word of that scene's narration excerpt, including excerpts that begin
mid-sentence. The image holds until the next scene's aligned start; holds are
not clamped to a minimum or maximum duration, and there is no scene-count cap.
Actual audio timing still requires each hold to be positive.

Choose **Pro** to run the deterministic Python editing director immediately
before FFmpeg rendering. It reads the audio-timed storyboard and render timeline,
adds short dissolves at section changes (or every eight scenes when no authored
section changes or fades exist), adds one-word uppercase editorial callouts about every
four scenes when none are authored, and mixes tagged sound effects when the
narration matches a cue. Matching effects rotate deterministically instead of
reusing the first file. Eligible sentences of at least 12 words receive smooth,
alternating 5% zooms; shorter scenes remain static. Overlays are rendered only
when image OCR confirms the text is missing. Hard cut and History do not run
the Pro director or use its effects.

Pro requires a permanent same-repository GitHub release with tag
`pro-sound-effects` and asset `ritzz-pro-sound-effects.zip`. The ZIP must contain
a root `manifest.json` and the referenced `.wav`, `.mp3`, `.m4a`, or `.ogg`
files. It may contain at most 512 files, 500 MiB unpacked, and 250 MiB
compressed. The repository cleanup utility refuses to delete this protected
release or tag. Example manifest:

```json
{
  "effects": [
    { "file": "whoosh.wav", "tags": ["transition", "whoosh"] },
    { "file": "impact.wav", "tags": ["impact"] }
  ]
}
```

The director uses the `transition`, `reveal`, `impact`, `click`, and `water`
tags when those cues are relevant; if the library has no matching tag, it
doesn't invent or substitute an effect. The workflow validates and safely
extracts this ZIP only when Pro is selected. Pro runs will fail clearly until
the release and asset are published.

The separate **RITZZ Creative Package Production_V2** workflow accepts a
voice-profile key instead of a provider selector. Enter a key from
`VOICE_PROFILES` in `modules/project/config.py`; the workflow resolves its
provider for credential checks and Smallest.ai alignment setup. Current
profiles are `marcus_elevenlabs` (uses the existing ElevenLabs voice ID secret)
and `john_smallest.ai` (uses the project's configured Smallest.ai voice ID,
currently `grant`). Profile keys are free text, so adding a profile to
`VOICE_PROFILES` does not require changing the workflow input. A new profile
can specify a direct `voice_id`, a `voice_id_env` secret name, or use the
project's Smallest.ai voice ID. Keep provider-specific API credentials in
GitHub Actions secrets.

Smallest.ai audio settings remain part of each project's
`production_config.json`, not workflow inputs. The defaults are Lightning v3.1
Pro, voice ID `grant`, language `en`, and Smallest.ai speed `0.85`. Change
`smallest_model`, `smallest_voice_id`, `smallest_language`, or
`smallest_speed` in the project configuration as needed. The separate
`voice_speed` setting remains the ElevenLabs default at `0.92`.
Smallest's current API documents Lightning v3.1 and Lightning v3.1 Pro; it does
not list Lightning 3.0, so the project config defaults to the supported v3.1
Pro model. The provider sends text in chunks of at most 250 characters
(Smallest recommends about 250 characters per request), joins returned WAV
audio, converts it to the pipeline MP3 format, and aligns each matching
text/audio chunk with WhisperX before storyboard timing. The alignment model
is loaded once per narration and cached between workflow runs; progress is
reported for each chunk. Preflight and tests do not call the paid synthesis API.

To enable Smallest.ai in Actions, create an API key in the Smallest.ai console
and save it as the `smallestai_api_key` Actions secret. The workflow maps it
to `SMALLEST_API_KEY` for the provider. This is separate from the Google OAuth
credentials used for YouTube.

Smallest.ai supports instant voice cloning through its dashboard or
`POST /waves/v1/voice-cloning`. Its current API accepts a clean 5–15 second
sample under 5 MB in MP3, WAV, MP4, or WebM. Only clone a voice you own or have
permission to use. Create the clone on the Lightning v3.1 Pro pool to use it
with the default `lightning_v3.1_pro` synthesis model, then set its returned
`voiceId` as `smallest_voice_id` in the project's `production_config.json`.
The voice ID is used for narration and is recorded in project metadata; the
API key is not. Check the clone's compatible `modelIds` if you choose a
different Smallest model.
Smallest documents the process in its
[Instant Voice Clone guide](https://docs.smallest.ai/models/voice-cloning/instant-clone-api)
and the
[Lightning TTS quickstart](https://docs.smallest.ai/models/text-to-speech/quickstart).

Smallest's synchronous TTS response does not provide character-level timing.
V2 installs WhisperX for a selected Smallest.ai profile and aligns the
completed audio to the supplied script before scene timing. Select
`marcus_elevenlabs` to use the existing RITZZ ElevenLabs voice.

Smallest.ai uses `smallest_speed` (default `0.85`); ElevenLabs uses
`voice_speed` (default `0.92`).
The configured duration remains a script-planning
target, not a hard minimum for generated audio. Narration must have a positive,
finite measured duration and valid character alignment; scene timing uses its
actual timestamps, so shorter narration can produce a shorter video. Audio is
never stretched.

At workflow dispatch, select `Ritzz-Explains`, `RitzzHistory`, `RitzzTech1`, or `Sakshath`.
The selected channel is shown in the review summary and controls which
channel-specific OAuth token is used for upload. The upload stage verifies the
token's authenticated channel title before it creates approval state or uploads
anything; it also checks YouTube's returned channel ID after upload.

The production job publishes a separate `ritzz-review-video-<project-id>`
artifact containing only the rendered MP4, in addition to the complete final
review ZIP. Production does not upload to YouTube. After reviewing the MP4,
the repository owner must dispatch
`.github/workflows/ritzz-creative-approval-upload.yml` from `main`, provide the
source run ID, project ID, and selected channel, and confirm the explicit
approval checkbox. The approval workflow validates the source run and limits
dispatch to the repository owner.
Download the MP4-only artifact and extract its MP4 into your local Downloads
folder for review. GitHub Actions artifacts are delivered as ZIP files; the
cloud runner cannot write directly to a reviewer's PC. To download and extract
only that MP4 directly into Downloads, use the PowerShell command shown in the
workflow summary (GitHub CLI must be authenticated):

```powershell
gh run download <run-id> --repo sakshatshetty/RitzzStudio --name "ritzz-review-video-<project-id>" --dir "$env:USERPROFILE\Downloads"
```

The repository owner watches the video and explicitly dispatches the private
upload approval workflow only after review. That workflow revalidates the exact
supplied title, description, tags, and thumbnail, builds the approved final
package, and uploads the video privately with the supplied metadata. It creates a separate
`thumbnail/processed_thumbnail.png` using the same Gemini spot-reduction mask
as the renderer and uploads that copy as the YouTube thumbnail; the supplied
source image remains unchanged. Public visibility is not enabled.

The creative ZIP root must contain `project.json`, the five named metadata/
thumbnail assets, the storyboard JSON, and every PNG referenced in
`image_files`. Example:

```json
{
  "project_id": "20261007_001",
  "topic": "Why Do Pirates Wear Eye Patches?",
  "target_duration_minutes": 8,
  "script_file": "script.txt",
  "title_file": "title.txt",
  "description_file": "description.txt",
  "tags_file": "tags.txt",
  "thumbnail_file": "thumbnail.png",
  "storyboard_file": "storyboard.json",
  "image_files": [
    "images/scene_001.png",
    "images/scene_002.png"
  ]
}
```

Storyboard scene excerpts must reproduce the supplied script exactly in order
when normalized for whitespace and punctuation. Each image is a readable
RGB/RGBA 1536×864 PNG named for its scene ID. The thumbnail must be a readable
RGB/RGBA PNG, at least 1280×720 and 16:9 (allowing one-pixel rounding). There is
no fixed scene-image or ZIP-member-count limit. The release ZIP and its total
expanded contents are each limited to 1 GiB.
This keeps packages below GitHub's 2 GiB per-release-asset limit while
accommodating full-resolution scene images. Image semantic relevance remains
a human-review responsibility.

### Resume a production

Choose `mode=RESUME`, and provide the project ID and source Actions run ID with
an unexpired checkpoint:

- `CONTINUE` reuses the completed voice, aligned storyboard, and render stages.
- `NARRATION` generates narration again, retimes the supplied storyboard, and
  rerenders.
- `STORYBOARD` reuses narration, retimes the supplied scenes, and rerenders.
- `RENDER` reuses the voice and timed storyboard and rerenders.
- `FINAL_PACKAGE` reuses the saved render and recreates the final review ZIP.

For an image-only correction during a `RENDER` resume, optionally provide both
`image_override_release_tag` and `image_override_scene_ids`. The release must
contain a valid `creative-package.zip` for the same project ID and unchanged
script. List one or more comma-separated scene IDs, such as
`scene_041,scene_042`. Only those image files are copied into the restored
project; the original voice, narration, timed storyboard, and other scene
images remain unchanged. The workflow rejects unknown IDs, changed narration,
or mismatched project/script inputs. Leave both fields empty for the normal
render-resume behavior. Overrides are not supported for other resume stages.

Changing the script or scene narration requires a new project ID and release.
Reruns do not regenerate Flow images. Runs that proceed to upload require the
repository owner's separate manual dispatch of the approval workflow.

## Legacy generated-creative workflow

Workflow file: `.github/workflows/ritzz-pipeline.yml` (named
“RITZZ Legacy Generated-Creative Pipeline” in Actions)

This workflow is retained for compatibility with existing checkpoints. It
still performs the former generated-creative flow described below; do not use
it for new user-supplied ZIP productions.

When starting a run, the GitHub form provides `Discovery mode`, `Test run`,
`Target video duration in minutes`, and `Minimum allowed video duration in
minutes`, `Project ID`, and `Rerun from stage`. Both duration fields default to
8 minutes, and the minimum cannot exceed the target. Leave `Rerun from stage` at
`new_run` for a new production. To resume an existing project, enter its exact
project ID and select the stage to retry; the workflow restores the latest
unexpired saved archive from the immediately preceding stage and skips topic
discovery and content creation.

Project reruns are supported from `voice_generation`, `storyboard_generation`,
`image_generation`, `render_video`, `metadata_packaging`,
`thumbnail_packaging`, and `private_upload`.
For example, choosing `render_video` restores the project's latest saved
image-stage archive, then runs rendering, video review, final metadata
packaging, packaging review, and (after approval) private upload. Failed
upstream stages are not silently repeated. The selected stage
must have its required preceding-stage artifact available in an unexpired
Actions artifact. Video and packaging approval environments remain in force
for reruns that reach those steps.

If image generation fails, the workflow also archives the partial image
manifest and project before marking the stage failed. Resuming at image
generation restores that archive and reuses only completed PNGs whose scene,
provider, prompt, and dimensions still match; missing, corrupt, stale, and
failed images are generated again. Progress is saved after each scene, so a
later provider failure does not discard earlier completed images.
For failures from runs made before partial image checkpoints were added, resume
falls back to the saved storyboard project and starts image generation from the
first scene.

Before tests or external providers run, the workflow validates that all required
secrets are present and that the Google client and token secrets decode to valid
OAuth JSON. This preflight makes no provider API calls, so it does not consume
quota or prove that a key has live service permission; provider failures still
stop their individual stage.

1. Run focused pipeline regression tests.
2. Research the configured format competitors for channel-relative outlier videos.
3. Generate original RITZZ ideas from those outliers and validate them with vidIQ.
4. Publish 3–5 qualified candidates in a GitHub issue and workflow artifact.
5. Wait for a trusted collaborator to select one of the candidate numbers.
6. Pause at the protected topic-approval environment.
7. Pause at the protected test-approval environment.
8. Run the existing Research -> Outline -> Script content workflow.
9. Upload the generated project artifacts to the GitHub Actions run.
10. Persist approved topic, competitor provenance, and cached vidIQ evidence with the project.
11. Generate and validate ElevenLabs narration with character alignment.
12. Build the narrative and audio-timed static storyboard.
13. Render the test video and complete applicable technical and semantic QA.
14. Pause for human video review and approval.
15. Generate final title, description, and tags from the completed production;
    reuse cached vidIQ evidence and save `metadata_packaging.json`.
16. Generate 3–5 original thumbnail concepts; a trusted collaborator selects
    one before a single clean artwork image is generated and exact hook text is
    composited with FFmpeg.
17. Run deterministic thumbnail checks and show the preview, clean artwork,
    selected concept, and review status before final packaging approval.
18. Upload the test video privately through YouTube OAuth after approval.
19. Keep the current run marked as a test run; public publication remains
   disabled.

Metadata packaging is resumable independently. A completed metadata artifact is
reused without another GPT or vidIQ call; a failed metadata stage can be retried
without rerunning discovery, topic selection, or media generation. Thumbnail
packaging is a separate resumable stage: it reuses completed concepts and
artwork, and retries do not repeat video production or metadata generation.
OpenAI generates concepts and only the human-selected concept's artwork.
FFmpeg adds the exact approved uppercase hook to a dedicated 1280×720 image;
the original clean artwork is also saved for visual review. Image-model text
cannot be proven absent mechanically, so the final human approval includes a
visual check of the clean art and thumbnail preview. Thumbnail concept QA
rejects a small or distant focal subject only when its composition does not
explicitly make it prominent, such as with a close-up or foreground framing.

Topic duplicate prevention reads the durable repository inventory at
`data/content_inventory.json`. Test runs do not write to this file and therefore
do not reserve or permanently exclude their selected topics. A future approved
V1 release will update the inventory with the final topic and publication data.

Topic discovery uses the configured competitor registry as its source of truth.
It compares successful videos against each channel's own baseline when enough
videos are returned, uses provider breakout scores when supplied, and retains
the source, channel, video, observed views, baseline/multiple, publication age,
and collection time when available. GPT generates original topic ideas from
that evidence; vidIQ keyword research validates those ideas, not a separate
trending/evergreen fallback pool. The workflow does not call unscoped trending,
rising, broader-trending, or long-tail fallbacks. It stops before approval if
fewer than two strong candidates pass inventory, editorial, and vidIQ checks.
The collaborator still chooses the topic; no highest-score candidate is
selected automatically.

## Repository setup

The original **RITZZ Creative Package Production** workflow needs these
provider and shared secrets:

- `ELEVENLABS_API_KEY`
- `RITZZ_VOICE_ID`
- `GOOGLE_CLIENT_SECRETS_B64`
- `GOOGLE_TOKEN_B64` for `Ritzz-Explains` (`@Ritzz-Explains`)
- `GOOGLE_TOKEN_RITZZ_HISTORY_B64` for `RitzzHistory` (`@RitzzHistory`)
- `GOOGLE_TOKEN_RITZZ_TECH_B64` for `RitzzTech1` (`@RitzzTech1`)
- `GOOGLE_TOKEN_SAKSHATH_B64` for `Sakshath` (`@SaranshExplains`)

The V2 workflow uses the same Google OAuth secrets. Its selected voice profile
determines which additional secrets are required:

- Smallest.ai profiles: `smallestai_api_key` (mapped to `SMALLEST_API_KEY`).
- ElevenLabs profiles: `ELEVENLABS_API_KEY`, plus the profile's `voice_id_env`
  secret when configured. `marcus_elevenlabs` uses `RITZZ_VOICE_ID`.

Store the Smallest.ai secret as the raw API key, not Base64; the provider sends
it as `Authorization: Bearer <key>`.

Create a separate OAuth token for each channel by authorizing the YouTube API
client while the corresponding channel is selected, then store each token file
as Base64 JSON in its named GitHub Actions secret. The existing
`GOOGLE_TOKEN_B64` remains the token for `Ritzz-Explains`. All three tokens
require the YouTube upload and read-only scopes. Selecting a channel whose
secret is missing fails during prerequisite validation, before production
starts.

The legacy generated-creative workflow still uses `OPENAI_API_KEY`,
`VIDIQ_MCP_API_KEY`, and any image-provider credentials it requires. Those
secrets are not passed to the primary Flow-package workflow.

The OAuth token must include both YouTube upload and read-only scopes so the
pipeline can verify the selected channel and perform one non-blocking
processing-status check after upload. To create a token for a channel, set
`GOOGLE_TOKEN_FILE` to a unique path, select that channel during OAuth, and run
`scripts/authorize_youtube.py`. Set `RITZZ_YOUTUBE_CHANNEL_TITLE` to its exact
channel title and run `scripts/verify_youtube_channel.py` before storing the
Base64 token as the matching Actions secret. Never reuse one channel's token
secret for another selection.

If channel verification fails with `invalid_grant`, Google has rejected the
stored refresh token because it expired or was revoked. Reauthorize that
channel with `scripts/authorize_youtube.py`, verify the new token with
`scripts/verify_youtube_channel.py`, Base64-encode the resulting token JSON, and
replace only that channel's Actions secret. Do not put token contents in source
control or workflow logs.

The `RITZZ_VIDEO_BITRATE` Actions variable is optional and defaults to `10M`.
The render and upload jobs use the same value; the upload gate rejects targets
or measured masters outside 8–12 Mbps.

Native required-reviewer environment rules are unavailable for this private
repository on its current GitHub plan. The primary Flow-package workflow uses
the separate owner-dispatched approval workflow described above instead.

The legacy generated-creative workflow uses these additional environments:

- `ritzz-topic-approval`
- `ritzz-test-approval`
- `ritzz-video-approval`

The legacy workflow requires issue write permission so it can create the topic
approval issue. Only trusted repository collaborators should reply to that
issue.

## Test-video rule

M8 and M9 runs are test runs. Generated or uploaded test videos must remain
private or unlisted. Public publication is disabled until the complete pipeline
and approval flow have passed validation. V1 is the first actual public video.

## Next M8 slices

- Add final public-publication approval and the V1-only public release path.
- Add scheduled M7 analytics collection after a test upload.


## Polish video workflow

**RITZZ Polish Video** (`ritzz-creative-polish.yml`) feeds from a finished
**RITZZ Creative Package Production_V2** run. Enter that run's ID; the workflow
checks it is a successful V2 run, restores that run's project checkpoint,
and runs `tools/video_polish/scripts/polish.py` on its rendered video, which adds handwritten
underlined editorial callouts (numbers, years, places, names, list items), text
sound effects with a mouse click every 3-4 scene changes, optional English
subtitles, and a colour grade with a light film grain. The result is uploaded as
the `ritzz-polished-video-<project_id>` artifact (MP4 plus `.srt`, 30 days), and
the polished video replaces the rendered video inside a new
`ritzz-creative-production-<project_id>-checkpoint` artifact. The polish run
does not upload to YouTube. To publish the polished version, dispatch **RITZZ
Private Upload Approval** from `main` with the *polish* run ID as
`source_run_id`; it accepts successful polish runs as well as production runs.
The saved technical QA result is from the original render; the polish run only
re-checks duration, resolution, H.264/yuv420p and audio.

Inputs: `source_run_id`; `editorial_style` (V1 handwritten + underline, V2
highlighter marker, V3 sticker pop, V4 label tape); `subtitle_style` (V1 classic,
V2 karaoke, V3 pop, V4 cinematic; V2 to V4 show each word as it is spoken);
`subtitles` (auto/on/off); `grade_preset`; `grade_strength` (use 0.5 for flat
white-background stickman videos); optional `name_fixes`
(`Misheard=Correct,...`) and `exclude_names`. Editorial text is always upper-case
and large; no run of 3 consecutive scenes is left without an editorial; and every
item of a spoken list gets its own callout. Fonts are bundled in
`tools/video_polish/fonts/` (OFL and Apache licences included). Dependencies live in
`requirements-polish.txt`, separate from `requirements.txt`.

### Polish sound-effects release

Run **RITZZ Polish Sound Effects Release** once. It synthesises the library
(`scripts/build_polish_sound_effects.py`: pencil scribble, pop, swish, keyboard
tick, ping and mouse click, 8 variants each) and publishes it as the permanent
release with tag `polish-sound-effects` and asset
`ritzz-polish-sound-effects.zip`. The workflow refuses to run if the release or
tag already exists, never deletes or overwrites it, and reports whether GitHub's
*Immutable releases* setting protects it. `delete_workflow.ps1` also refuses to
delete the `polish-sound-effects` release/tag. The polish workflow fails clearly
until the release exists.
