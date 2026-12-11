# ARTS review application

This directory contains the deployable review application and keeps each
runtime concern isolated as the system grows.

```text
webApp/
├── frontend/   React reviewer interface
├── backend/    Local Ada SSH connection service
├── database/   PostgreSQL migrations and initialization (placeholder)
├── ml/         Model-serving integration code (placeholder)
└── compose.yaml
```

Run the current frontend from this directory:

```sh
docker compose up --build
```

The existing research and training packages at the repository root remain the
source of truth. The `ml` directory is reserved for the application-facing
adapter or inference service rather than duplicate model-training code.

## Connect to Ada from the local review app

Run Windows OpenSSH first if Tesla or Ada has no trusted key on this PC.
Verify the displayed fingerprints with the department before accepting them.
The app uses the host keys saved in `~/.ssh/known_hosts` for both SSH hops.
If the backend runs under a restricted account, set `ARTS_ADA_KNOWN_HOSTS`
to a readable file containing only the already trusted Tesla and Ada entries.

```powershell
$uniUser = Read-Host 'University username'
ssh -J "$uniUser@tesla.ce.pdn.ac.lk" "$uniUser@10.40.18.12" exit
```

From the repository root, start the backend in one PowerShell window:

```powershell
python -m venv data/tools/arts-ada-venv
& data/tools/arts-ada-venv/Scripts/python.exe -m pip install -r webApp/backend/requirements.txt
if (Test-Path data/ada-known-hosts) {
    $env:ARTS_ADA_KNOWN_HOSTS = (Resolve-Path data/ada-known-hosts).Path
}
& data/tools/arts-ada-venv/Scripts/python.exe -m uvicorn webApp.backend.ada:app --host 127.0.0.1 --port 8000
```

Start the review UI from the repository root in another window:

```powershell
npm.cmd --prefix webApp/frontend ci
npm.cmd --prefix webApp/frontend run dev
```

To stop the app, click **Disconnect** on the Ada connection page, then press
**Ctrl+C** in both PowerShell windows.

Open `http://127.0.0.1:5173`, select **Ada connection**, then enter your university username
and both passwords. **Connect to Ada** opens the two SSH connections. Use
**Disconnect** to close both. The local backend uses passwords only for the sign-in
and never writes them to disk. This panel is available only in the local Vite app.

After you connect, leave the session open. The local backend can inspect GPU
availability and check the expected checkpoints, features, FFmpeg and Whisper
through that existing session. It never needs another copy of your password.

## One-time audio setup on Ada

The local backend can start the fixed `setup_ada_audio.sh` task through a connected
Ada session. It creates a dedicated `envs/whisper_vadd` environment and caches
the public Whisper turbo checkpoint in `models/whisper`, both under the approved
project directory. It leaves the video training environment alone. The task
writes its status and log under `arts_audio_setup/` in the same directory.

The audio worker uses Sanjeevan’s exact prompt2 and Silero vadD settings. It
requests word timestamps, maps them from the compacted audio back to the
recording, and applies the existing project command phrases. Speech regions alone
do not establish clear-audio coverage. Run one approved LS recording with known
speech before using the results for comparison.

## Review one video

1. Connect to Ada, then open **Review** and choose an approved recording.
2. Choose the object detector, action spotter and audio model. The default is YOLOv8m, `spot_yolov8m` and Whisper turbo with prompt2 and Silero vadD.
3. Choose **Upload and analyze on Ada**. The API sends the video and a small worker bundle over SFTP into a new private folder under `/scratch1/e21-fyp-arts/e21031/arts_review/`. Ada selects the GPU with the most free memory. The Review page shows the current transfer or processing stage.
4. The backend collects the timeline and runs the rules locally. Review shows the models used, the analysis outcome, candidate counts, timeline warnings and the decision for each rule. The latest saved report in `data/outputs/ada-reviews/<job-id>/` is restored after a backend restart. The Ada job log and inputs stay in the corresponding private Ada folder.

| Selection | Configured models |
| --- | --- |
| Object detector | YOLOv8m, YOLOv8s, YOLOv8n and YOLOv8x. |
| Action spotter | `spot_yolov8m` uses YOLOv8m features. `spot_yolo` uses YOLOv8s features. Changing the object detector keeps the action spotter paired with its training backbone. |
| Audio model | Whisper turbo, base, small, medium and large-v3 use prompt2 and Silero vadD. The one-time audio setup installs turbo. Other variants require their official checkpoint in the configured project model folder. |

The app checks for readable model files on Ada. The worker checks checkpoint
compatibility at runtime. The ResNet50 spotter, RT-DETR, Faster R-CNN and the
clip classifier require separate Review integration.

The Ada environment needs FFmpeg on `PATH`, CUDA, PyTorch, OpenCV and Ultralytics. The video worker uses the existing `/scratch1/e21-fyp-arts/e21031/envs/yolov8` environment. The app starts one review at a time. If SSH drops during model execution, reconnect in the same backend session to collect the existing detached job.

Results are for development. The current model outputs use the training export's candidate floor and report unknown coverage. Validated visibility and per-class thresholds are still pending, and the normal rule configuration leaves clinical decisions pending.

## Rules report returned to the app

The backend submits the combined audio and video timeline to the rules engine.
It saves the full [rules report](../docs/rule_engine/output_contract.md) as
`report.json` and returns it under `report` when the browser polls `GET /api/ada/review`.
The current report version is `16`.

| JSON field | How the app uses it |
| --- | --- |
| `phase`, `message` | Show upload, processing, completion, or a job error. The completed phase is `done`. |
| `transfer`, `elapsed_seconds` | Show bytes sent to Ada, an estimated upload time remaining when the total size is known, and time elapsed. |
| `audio`, `models`, `evidence` | Show the audio outcome, the selected or executed models and candidate counts from the completed job. |
| `report.overall.summary` | Show the assessment summary from the engine. |
| `report.rules[]` | Show one row per engine result. Pending rows share the approval message, with individual reasons in the saved report. |
| `report.timeline.anomalies`, `report.timeline.events` | Show timeline warnings and timestamped events after preparation. |
| `report.rules[].evidence`, `timestamps`, `flags` | Preserve the evidence IDs, times, and flags in the saved report for review. |

The browser uses the engine's `kind` to display Pass, Pass (inferred), Fail,
Unable to Verify, Not Evaluable, Pending, Assumed, or Engine Error. The rules
engine owns every assessment decision.

The app shows the active Ada processing stage when available. Transfer estimates
use the measured upload rate. Analysis shows elapsed time because the duration
depends on the video and shared GPU load.

## View and compare reviews

Use **Completed runs** to reopen an earlier report. To run the same recording
with different models, keep the video selected, change the model choices, and
choose **Run again on Ada**.

**Step results** shows the overall outcome, the counts for each result, and a
status on every step. Open a step to see its reason, timestamps, and any
evidence linked by the rules engine. Expand **Model and evidence details**
to inspect the underlying predictions and thresholds in the app.
**Download HTML report** remains available for an offline copy.

The **Confidence cutoffs** table shows recorded model-export and engine evidence
cutoffs. Older runs can show a cutoff recorded in an excluded event or a value
from the current configuration when a local rerun reproduced the archived
engine report. These sources are labeled in the table. The backend snapshots
exact applied engine cutoffs for new runs after it restarts with this update.

The local Vite server reads the completed artifacts from
`data/outputs/ada-reviews/<job-id>/`. Saved reports can be opened while
disconnected from Ada. The rule report retains its existing version and format.

## Ground-truth reference

The completed review opens on **GT reference sequence**. It checks the 16 steps
in the 11 December 2026 ARTS training reference against the saved predictions.
Open any step for evidence, timestamps and ordering. **Pass (inferred)** can
mean both paddles were already detected on the chest by a given time. The
individual pickup and placement timestamps and order may still be unverified.
The screen step reports the measured button-to-screen delay when available.
The reference gives no maximum delay.

**Adjust confidence thresholds** rechecks the saved predictions in the browser.
**Standard review** and **Presentation demo** remain available in **Report
view**. Select and run different models for a new set of predictions.

New Ada jobs collect exact reference phrases and standalone `Stop` and
`Start` from word-timed audio. Saved jobs from earlier app versions only
have their original command candidates. A trusted trained machine-sound
classifier can be enabled by setting `ARTS_ADA_CHARGING_MODEL` to its
absolute path on Ada before starting the local backend. The charging step is
Not Evaluable when a classifier result is unavailable.

## Presentation demo

Select a completed run and choose **Report view → Presentation demo**, or open
`http://127.0.0.1:5173/?view=demo` for the latest completed run. The checklist
ticks direct and inferred passes. Failed and unverifiable steps have their
own outcome labels. The demo and its report downloads carry the engine's
**DEMO ONLY** notice.

Open **Adjust confidence thresholds**, set the video or audio confidence
minimum, and click **Recheck steps** to
re-evaluate the saved timeline with those cutoffs. The HTML download shows
the applied cutoffs. The demo filenames include both percentages.

Vite runs the demo locally through the same rule engine. On Windows it uses
the Ada app's local Python environment. For another installation, set
`ARTS_DEMO_PYTHON` in the environment that starts Vite.

To archive a default-cutoff demo report as a local file, run the following
from the repository root in the project's Python environment.

```powershell
$runFolder = 'data/outputs/ada-reviews/<job-id>'
python -m rules.run --events "$runFolder/timeline.json" --config configs/rule_engine/demo/rules_presentation.yaml --output "$runFolder/report.presentation.json"
```

The presentation configuration enables the existing rule implementations with
the same criteria, dependencies, timing settings, and confidence cutoffs as the
standard configuration. The command reuses the local saved timeline. It writes
a separate demo artifact alongside the standard `report.json`.

### Review evidence and Master JSON

The backend stores the video-object, video-action and audio producer files
under `review_evidence/` in the local run folder. The Master JSON combines their
observations on the synchronized clock. In the app, **Model and evidence
details** shows the derived candidates and model predictions.

For three standalone producer documents, the same validator can be run from
the repository root. Supply the verified session duration with
`--duration-seconds` if none of the files contains it.

```powershell
python -m pipeline.review_observations --objects video_objects.json --actions video_actions.json --audio audio_events.json --output master_observations.json
```

The demo compares each paddle to its matching zone on the same decoded frame.
It requires an observed transition into the zone, then checks overlap and
stability across frames. Gel candidates combine a timestamped gel action with
a sustained, unambiguous visit near one zone. Each derived candidate carries
its supporting detection IDs and method. These geometry settings are
experimental. The normal rule catalog evaluates its original timeline.

Zone detector boxes describe location. Reviewed visibility intervals can be
supplied in `region_visibility.json` in the saved run folder. The demo checks
the session and stream. Include all reviewed visible intervals for each listed
region, and omit regions with incomplete review.

```json
{
  "session_id": "<job-id>",
  "stream_id": "video_1",
  "origin": "human_review",
  "visibility": {
    "region:apical_zone": [[4.0, 6.5]]
  }
}
```

## Preview confidence thresholds

Open **Confidence editor** below the completed review of a labeled validation
recording. Set global minimum scores for video actions and audio commands, or
choose one event label and override its minimum. The preview lists candidates
that meet your settings with recording timestamps and scores. It uses the saved
timeline and raw action candidates, including those excluded from the rules
timeline. The browser keeps settings per model configuration. **Reset thresholds** restores
the full candidate preview.

Use the validation split for threshold selection. The editor filters the preview
locally. Ada inference and the rules report use their configured thresholds.

## Where the code lives

| Path | What it does today |
| --- | --- |
| `frontend/src/App.tsx` | Shows the Review and Ada connection pages. |
| `frontend/src/components/VideoDropZone.tsx` | Lets you choose a video on your PC. The file stays in the browser. |
| `frontend/src/components/AdaConnection.tsx` | Shows the sign-in form, current connection status and disconnect button. |
| `frontend/src/components/ReviewRun.tsx` | Lists available Ada models, uploads an approved recording and checks job progress. |
| `frontend/src/components/ReviewArchive.tsx` | Switches between saved runs. |
| `frontend/src/components/ReviewResults.tsx` | Displays and downloads model details, evidence and rule results. |
| `frontend/src/components/ConfidenceEditor.tsx` | Previews thresholds on saved audio and video candidates. |
| `frontend/src/components/NavigationRail.tsx` and `frontend/src/styles.css` | Provide navigation and layout for both pages. |
| `frontend/vite.config.ts` | Sends local `/api/ada` requests to the FastAPI backend. |
| `frontend/savedReviews.mjs` | Lists and reads completed local runs and serves their object detections. |
| `backend/ada.py` | Uses one endpoint to connect to Tesla, open Ada through it, check the connection and disconnect. |
| `backend/review.py` | Transfers the video, launches the Ada job, fetches its outputs and builds the local rules report. |
| `backend/requirements.txt` | Lists the backend packages. |

The model and rules logic lives outside `webApp/`:

| Folder | Role |
| --- | --- |
| `pipeline/video_review.py`, `pipeline/review_models.py` and `schemas/` | Define model compatibility, run inference for one video and write the shared timeline format. |
| `video/` and `arts_training_kit/` | Object detection, temporal action spotting and model utilities. |
| `audio/` | Audio extraction, transcription and command detection. |
| `rules/` and `configs/rule_engine/` | Assess a prepared timeline and produce the report using the configured rules. |
| `annotation/` | Builds reference timelines from annotations for comparison. |
| `data/` | Ignored local workspace for environments, participant recordings, predictions and reports. |
