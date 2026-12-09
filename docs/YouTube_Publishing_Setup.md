# YouTube Publishing Setup

The live provider is opt-in. Existing workflows continue to use `FakeYouTubeProvider` unless a `YouTubeProvider` instance is passed to `PublishingEngine`.

## Credentials

1. Create OAuth desktop credentials in Google Cloud for the YouTube Data API v3.
2. Keep the downloaded client secret outside source control, for example `secrets/youtube-client-secret.json`.
3. Choose a writable token path outside source control, for example `secrets/youtube-token.json`.
4. Install the Google packages from `requirements.txt`.

The first live publish opens the local OAuth consent flow and stores the refreshable token at the configured token path. Credentials are never embedded in project artifacts or source code.

To authorize without uploading a video, run `scripts/authorize_youtube.py`. It
only initializes the YouTube OAuth service and saves the token configured by
`GOOGLE_TOKEN_FILE`.

For the three-channel workflow, create a distinct token file per YouTube
channel. Before each authorization, set `GOOGLE_TOKEN_FILE` to a different
path, complete OAuth with the intended channel selected, and verify the saved
token with `scripts/verify_youtube_channel.py` before encoding it as a
repository secret. Set `RITZZ_YOUTUBE_CHANNEL_TITLE` to the exact channel title
being authorized when running that script. Configure
`GOOGLE_TOKEN_B64` for `@Ritzz-Explains`,
`GOOGLE_TOKEN_RITZZ_HISTORY_B64` for `@RitzzHistory`,
`GOOGLE_TOKEN_RITZZ_TECH_B64` for `@RitzzTech1`, and
`GOOGLE_TOKEN_SAKSHATH_B64` for `@SaranshExplains` (channel title `Sakshath`). The workflow checks that the
selected token resolves to the expected channel title before production and
again before uploading.

## Provider wiring

```python
from modules.publishing import PublishingEngine, YouTubeProvider

provider = YouTubeProvider(
    credentials_file="secrets/youtube-client-secret.json",
    token_file="secrets/youtube-token.json",
)
engine = PublishingEngine(projects_dir, provider=provider)
```

Live upload still requires both `approval.json` and `schedule.json`. A scheduled upload is sent as a private video with YouTube's `publishAt` timestamp. No live upload is performed by the test suite.

Create the approval as a separate step after a human has reviewed the final video and packaging. `publish_project` will not create or overwrite approval; its `approved_by` value must match the identity in the existing approved artifact:

```python
engine.create_approval(project, approved=True, approved_by="reviewer")
result = engine.publish_project(
    project=project,
    video_file=final_video,
    title=selected_title,
    description=description,
    metadata=metadata,
    approved_by="reviewer",
    scheduled_for="2026-10-03T12:00:00+00:00",
)
```

This guards against an orchestration call implicitly approving its own upload. A live upload still requires deliberate use of the configured OAuth provider and is not run by offline tests.

## Uploading a Claude video release

`creative_package_Claude_Video.bat` creates a GitHub release from the single
`.mp4`, Flow-ready `.txt`, and `thumbnail.png` in
`D:\AIStudio\Projects\Ritzz\Default\Ritzz_4_Master_Prompts\temp_claude`.
The release tag comes from the text's `#Project ID` section; the release assets
are named `Video.mp4`, `Flow_Ready.txt`, and `thumbnail.png`.

Run the `Ritzz_Upload_Manually_Edited_Video` workflow on `main`, provide that release tag,
select the YouTube channel, and confirm private-upload approval after reviewing
the video. The text must contain non-empty `#Title`, `#Description`, and `#Tags`
sections. Put one tag on each line. `#Category ID`, `#Made for kids`, and
`#Notify subscribers` are optional; they default to `27`, `false`, and `true`.
This workflow always uploads privately. Its channel verification requires
YouTube upload and read-only OAuth scopes.