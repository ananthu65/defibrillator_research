# What the rule engine needs from upstream

For: Ananth (video postprocessing, pipeline) and Sanjeevan (audio command detection).
Owner: Arnikan (rule engine). Status: draft, 2026-10-10.

The rule engine reads one merged timeline of `schemas.event.Event` records (see
`docs/contracts.md`). It decides Pass/Fail itself, so upstream should report **only what was
observed**: no ordering, no gap-filling, no inference, no scores. Inference (for example which
paddle was placed first when only one zone is visible) happens in the rule engine.

## Names

Emit the **agreed canonical names** directly. The reference list is
`configs/rule_engine/vocabulary.yaml` (`events:` section). That file also maps a few legacy
labels as a safety layer, but new outputs should not rely on it. A name that is not in the list
is kept in the report and flagged as unknown, and no rule uses it. To add or rename a name,
agree it with Arnikan and add one line to `vocabulary.yaml`.

## General rules for every event

| Field | Requirement |
|---|---|
| `event_name` | A canonical name from the lists below |
| `start`, `end` | Seconds on the recording's common clock. A point event has `start == end`; a state (for example "zone visible") is an interval |
| `confidence` | 0–1; record what it means in `metadata.confidence_kind` |
| `source` | `video` or `audio` |
| `metadata` | Provenance (model, frame, etc.) |

- **Repeated events:** report every occurrence. The rule engine decides which one counts.
- **One recording:** all events must come from one recording, with one camera angle. Events with
  no camera angle (for example audio) are fine.
- **Event time:** the rule engine orders and times events by their **`start`** time.

## Upstream owns detection quality

These belong to video postprocessing and audio command detection, not the rule engine:

- **Merging duplicate detections:** one real action or command should be one event. For
  example, the same shock detected over several frames, or a command split across two
  transcript segments, should arrive as one event. The rule engine does **not** merge events. If
  it sees two shocks, it flags `multiple_shocks` and says whether they fall within
  `simultaneous_window_seconds` ("possibly the same shock detected twice").
- **Choosing confidence thresholds:** each model's owner selects and validates its threshold in
  pilot validation, and emits only events it considers confident.
- **Rule-engine safety check:** the rule engine keeps its own configurable confidence check
  (`configs/rule_engine/engine.yaml: confidence_thresholds`). A threshold of `0` disables it.
  To avoid applying two different thresholds to the same events, we need to agree which side
  applies them (open item 6).

## Timeline header (requested)

Please send a header with each timeline, alongside the events:

| Field | Meaning |
|---|---|
| `recording_id` | The recording / task ID (for example `P03_LL`) |
| `camera_angle` | The single camera angle the video events come from |
| `duration_seconds` | Length of the recording |
| `analyses_run` | Which analyses actually ran, for example `{video: true, audio: true}` |

**Why:** without `analyses_run`, a timeline with no audio events could mean "nobody gave a
command" (a learner mistake) or "audio analysis did not run" (no evidence). The rule engine
must not blame the learner for missing data, so today it has to treat both cases as unknown.
`duration_seconds` lets it tell "the event never happened" from "the recording was cut short".
The rule engine will use the header for coverage (Increment 4). The format is a proposal to
agree; it can be a small wrapper around the event list, so the `Event` schema does not change.

**Optional fields (Increment 10):**
- **`visibility`:** when each placement zone, and the defibrillator screen (`region:screen`,
  D-094), was in view, as `{"region:apical_zone": [[start, end], ...]}` in seconds, sorted and not
  overlapping. The shock time comes only from the shock seen on the screen (D-093), so the
  screen's visibility decides whether R5 and every shock-dependent rule can be judged. Each
  paddle's visibility (`region:apical_paddle`, `region:sternal_paddle`, D-108) decides whether a
  missing button press can be judged (R4). A rule
  asking about a time window then gets that window's coverage: visible throughout → covered;
  visible for part → unknown; never visible → not covered (D-092).
- **`flags`:** `["annotation_coverage_assumed"]` marks a timeline built from annotation data. The
  rule-engine annotation adapter sets both fields. A model pipeline can send `visibility` the same
  way, once zone visibility comes from the video models (OQ-004).

## From video postprocessing (Ananth)

### The ARTS Master JSON v1.0 is the rule engine's input (2026-12-11, D-137)
The merged file (`arts_master.json`, `schema_version: arts-observations-v1.0`) is read directly by
`python -m rules.run --events arts_master.json`. To make it complete (OQ-079, OQ-080):
1. **Region visibility** (top priority): optional `coverage.<video stream>.regions: {region: [[start, end],
   ...]}` for `apical_zone`, `sternal_zone`, `screen`, `apical_paddle`, `sternal_paddle` (and the learner's
   hand). `analyzed_ranges_s` alone says where the model ran, not what was in view.
2. **Clear audio** (top priority, with Sanjeevan): `coverage.<audio stream>.clear_ranges_s: [[start, end],
   ...]`.
3. **Sync offsets:** confirm that event times are already corrected by `sync_offset_s`.
4. **Audio confidence:** a confidence per command instead of `null` (with Sanjeevan).
5. **Event names:** the canonical names (`configs/rule_engine/vocabulary.yaml`); an unknown name is
   flagged `unknown_labels_present`, never guessed.

### Top priority: visibility intervals for every region (2026-11-24, D-128)
The video pipeline must provide **visibility intervals for each region**: both placement zones
(`region:apical_zone`, `region:sternal_zone`), the defibrillator screen (`region:screen`), each paddle
(`region:apical_paddle`, `region:sternal_paddle`) and the learner's hand (`region:hand`, proposed
name). Use the same header format the annotation adapter uses: `"visibility": {"region:apical_zone":
[[start, end], ...]}` in seconds, sorted and not overlapping (see "Timeline header" above).
- **Why:** a "wrong place" Fail also claims the step was not done in the right place, so it needs
  the region in view over the window where the correct occurrence would have been (D-128). Without
  visibility intervals, **every video wrong-place Fail (R1, R2, R3, R4, R6, R8) becomes Unable to
  Verify**, and every missing-step Fail too (D-092).
- **Priority:** top, alongside Sanjeevan's clear-audio intervals (the same requirement for audio).

### Action events

| Canonical name | Meaning | Used by | Priority |
|---|---|---|---|
| `gel_applied` | Gel applied (one event per application) | R1 | Required |
| `first_paddle_taken` | First frame where the first paddle is clearly visible | R2 | Required |
| `second_paddle_taken` | First frame where the second paddle is clearly visible | R2 | Required |
| `first_paddle_placed` | **First placement time**: the first time either paddle is placed firmly on the chest | R2, R8 | Required |
| `apical_paddle_placed` | **Per-paddle placement**: apical paddle placed in its zone | R8, R3 | Required |
| `sternal_paddle_placed` | **Per-paddle placement**: sternal paddle placed in its zone | R8, R3 | Required |
| `paddles_firmly_on_chest` | Both paddles stable in the approved zones | R3 | Required |
| `both_paddle_buttons_pressed` | Both discharge buttons pressed | R4 | Required |
| `apical_gel_applied`, `sternal_gel_applied` | Gel applied to that placement zone, one event per application (D-111) | R1 | Required for a per-zone R1 (otherwise R1 falls back to counting `gel_applied`) |
| `shock_delivered_on_screen` | New shock indication on the approved screen (exactly one per recording expected) | R5, R3/R4 inference, shock time (the only source of the shock time, D-115) | Required |
| `paddles_removed_after_shock` | Paddles removed from the chest | R6 (never used as evidence of a shock, D-115) | Required |
| `apical_paddle_taken`, `sternal_paddle_taken` *(proposed names)* | **Per-paddle taken**: which paddle was taken | Future checks on R2/R8 | If feasible |

### Zone visibility

**Zone visibility** is required for R8. In some camera angles only one placement zone is
visible, and R8 is then Unable to Verify (no one-zone inference since D-116). The rule engine must
know which zones were visible, and when.

| Canonical name *(proposed)* | Meaning |
|---|---|
| `apical_zone_visible` | Interval during which the apical placement zone is visible |
| `sternal_zone_visible` | Interval during which the sternal placement zone is visible |

- **No event for a zone** means the zone was not visible.
- **No zone information at all** means visibility is unknown, and R8 then reports Unable to
  Verify.

The format is a proposal to agree; it fits the current `Event` schema without changes.

Raw `object_visible:<class>` events are not used as rule evidence.

### Annotation export (for the final CVAT backups)

Ananth runs the rule engine's exporter and audit on the final backups and sends back only the
records, the export manifest and the audit outputs, never media (D-083, D-085). Instructions and
the items to fix in the backups:
[docs/annotation/rule_engine_export_howto.md](../annotation/rule_engine_export_howto.md).

### Per-zone gel applications (D-111)

Video postprocessing should produce **per-zone gel application events**, `apical_gel_applied` and
`sternal_gel_applied`, from the `learner_hand` and zone detections, using the same logic as the
rule engine's exporter (Step 9d, `annotation/derive_gel_applications.py`). This mirrors the
per-paddle placements.
- **Proximity:** the hand box near a zone box (gap over the frame diagonal), not overlap.
- **Nearest zone:** the nearer zone only when the other is clearly further.
- **Visits and dwell:** a minimum number of frames near the zone; short dips allowed.
- **Gel phase:** before the first paddle placement.

It should also report, per zone, whether an application **could have been seen** (zone and bottle
hand in view during the bottle period), as the visibility of regions `apical_gel` and
`sternal_gel`. Without these, R1 falls back to counting `gel_applied` events against zone
visibility, a weaker proxy (D-113, A-026). The exporter's settings are placeholders, to be tuned
from `gel_validation.md` before they are reused.

### Sanity checks needed from video postprocessing

The rule engine cannot see boxes, only events. These checks have to happen where the boxes are,
before events are produced. Each failure should be reported with the recording, the frames and
the objects, and not silently corrected.

| Check | Why |
|---|---|
| **Placement zones never move while the paddles do.** A zone box that follows a paddle's motion is a mislabelled paddle (or a paddle labelled as a zone) | Zone visibility (R8, R2, R6) and "in zone" (R3) would be judged against a moving target |
| **At most one apical and one sternal paddle per frame** | Two boxes of one paddle class in one frame means one is the other paddle, so per-paddle placements would be wrong |
| **Paddle identity kept over time.** The apical paddle stays apical from when it is taken until it is put back, and is not swapped with the sternal one between frames or after occlusion | R8 (apical before sternal) depends entirely on which paddle is which |

The rule engine checks the results of these at the event level (D-071): an event expected once
that appears more than once raises `count_violation`, marked "possibly the same incident
detected twice" when the two are within the simultaneous window. Two or more placements of one
paddle and none of the other raises `paddle_identity_conflict`. These catch problems that slip
through, but they cannot show which frame went wrong, so the checks above are still needed
upstream.

## From audio command detection (Sanjeevan)

Command names follow the A1–A6 wording in the supervisor's proposal. **All names and phrases are
provisional** until the medical-faculty supervisor confirms them.

| Canonical name | Command | Rule |
|---|---|---|
| `oxygen_away_command` | Free-flow oxygen away | A1 |
| `continue_compressions_command` | Continue chest compressions (before the shock) | A2 |
| `stand_clear_command` | All stand clear | A3 |
| `stop_compressions_command` | Stop chest compressions / hands off | A4, A8 |
| `start_compressions_command` | Start or resume chest compressions (after the shock) | R7/A6, A8 |

- **Unambiguous commands:** emit the action-specific name, one event per detected command.
- **Ambiguous phrases:** some phrases (for example "continue CPR") mean continue before the
  shock and restart after it. Audio detection cannot know the shock time, so these may keep the
  current label `resume_compressions_command`. The rule engine resolves it by position relative
  to the shock.
- **Current state:** `configs/pipeline.yaml` emits only `oxygen_away_command`,
  `stand_clear_command` and `resume_compressions_command`. Stop and shock are missing.
### Requests from the rule engine (2026-11-09, D-125)
The command events from `detect_commands` are the rule engine's audio input (D-125; please confirm
it is final, OQ-067). The phrase list in `configs/pipeline.yaml` is the single list (OQ-069).
1. **Top priority: a separate start command, and word timestamps** (updated 2026-11-24).
   - **Why:** today "continue", "resume" and "start" are merged into `resume_compressions_command`,
     and each event carries its Whisper segment. The engine resolves such a command only when its
     whole segment is certainly before or after the shock, beyond the 1.0 s cross-modal tolerance
     (D-125). So a restart said within about that tolerance of the shock stays unresolved, and
     **R7/A6 gives Unable to Verify even when the learner was correct**.
   - **Asked:** emit `start_compressions_command` for start phrases (and `continue_compressions_command`
     for an unambiguous continue), and the command's own start time from word timestamps
     (faster-whisper `word_timestamps=True`). That also lets the engine order two commands said in
     one segment.
2. **Detect the other missing commands:** "Stop", and **"Charging" and "Applying gel", now compulsory**
   (A9, A10, D-134) (OQ-009). Until they are detected, **A4, A8, A9 and A10 give Unable to Verify**. The
   shock command is no longer needed: it is not part of the GT procedure (D-135).
3. **Use the GT wording** (the Ground-Truth Procedure Sequence v1.0, 2026-12-11): "Free flowing oxygen
   away", "All stand clear", **"Continue chest compressions"** ("chest" is compulsory, D-136; today's list
   has only "continue compressions", which strict matching wouldn't find in the GT wording), "Charging",
   "Applying gel", "Stop", "Start".
4. **The defibrillator's charging tone** (GT step 5): a compulsory step since 2026-12-12, rule A11 (D-139),
   from `tone_detect_V1`. The rule engine reads it as the audio event **`charging_sound`**, one event per
   run of the tone (start, end). Asked (OQ-081): **every run** of the tone, not only the first; **a score
   per run** (for example the band contrast in dB), instead of a null confidence; **where the audio was
   clear enough to hear the tone**; the cause of the pilot's one miss (P26) and results beyond LS audio.
   Until then A11 passes on any tone before the shock and never fails while the shock is on the screen.
5. **Top priority, alongside Ananth's region visibility: clear-audio intervals** (OQ-068; details
   below). Without them every missing command and every audio "wrong place" Fail (D-128) is Unable
   to Verify.
6. **Single-word phrases** (such as "stop", "start"): match whole words only. (The shock command and its
   guards against "shock delivered" and "no shock advised" are no longer needed: the shock command is not
   part of the procedure, D-135.)
7. **Unrecognised speech:** keep it for review. It is what learners said, so it is data: under the
   gitignored `data/` folder, never committed.
8. **Confirm the input format** is final (OQ-067). Strict or lenient phrasing is an open question
   about your matching (OQ-066).

### Phrases from the lecturer's ground-truth video (2026-11-24; proposed, for supervisor approval)
The rule engine keeps no phrase list (D-125): these are for `configs/pipeline.yaml`. Everything below
is **proposed** until the supervisor approves the phrases (OQ-010, OQ-065). Single words ("stop",
"start", "shock") need exact, whole-word matching; prefer the longer forms. Charging and "applying
gel" are compulsory commands (`charging_command`, `gel_announcement_command`, placeholder names
until you confirm them; D-127, D-134).

| Command | Lecturer said | Candidate variants |
|---|---|---|
| Oxygen away | "free flowing oxygen away" | oxygen away, O2 away, move the oxygen away, remove the oxygen, oxygen off |
| All stand clear | "all stand clear" | stand clear, everyone clear, everybody clear, all clear, everyone stand back, everybody away |
| Continue compressions | "continue chest compressions" ("chest" compulsory, D-136) | continue compressions, continue CPR, keep going with compressions, carry on compressions |
| Charging | "charging" | charging the defibrillator, charging now, charging to [N] joules |
| Applying gel | "applying gel" | gel applied, putting gel, applying the gel |
| Stop CPR | "stop" / "stop CPR" | stop compressions, hands off, stop chest compressions, pause compressions |
| Start CPR | "start" / "start CPR" | start compressions, resume compressions, resume CPR, restart CPR, continue CPR (after the shock) |

- **Clear-audio intervals (requested, OQ-068; format to agree):** the intervals where a spoken
  command would have been recognised, for example from Whisper's per-segment confidence
  (`avg_logprob`) and `no_speech_prob`, plus noise or silence handling; the thresholds are your
  engineering choice. Without them, a missing command is `unknown`: Unable to Verify, never Fail
  (D-122).
- **Input format (OQ-067):** detected command events are preferred. If the audio branch can only
  send a raw transcript (segments with text, times, confidence and, ideally, word timestamps), the
  rule engine's fallback adapter turns it into command events (D-124). Command detection stays
  your area; the adapter is only a fallback.
- **Learner speech is data:** the fallback adapter's review list of unrecognised speech
  (`unrecognised_speech.csv`) contains what learners said. It is written only under the
  gitignored `data/` folder and never committed (D-124).

## Open items to agree

1. **Per-paddle placement:** how video postprocessing will produce `apical_paddle_placed` and
   `sternal_paddle_placed`. CVAT has no per-paddle placement tags today. Likewise the per-zone gel
   applications (`apical_gel_applied`, `sternal_gel_applied`) from the `learner_hand` and zone
   detections (D-111).
2. **Zone visibility:** the format, and for annotation timelines, where it comes from
   (`events.jsonl` has no zone tracks).
3. **Per-paddle taken events:** whether they are feasible, and their final names.
4. **Command names:** the audio stop, "charging" and "applying gel" commands, and the final names after
   supervisor confirmation.
5. **Audio coverage:** the clear-audio intervals and their format (OQ-068).
6. **Confidence thresholds:** which side applies them (upstream, the rule engine, or both with
   the same values), so they are not applied twice with different values.
7. **Timeline header:** whether upstream can provide `recording_id`, `camera_angle`,
   `duration_seconds` and `analyses_run`, and in what format.
8. **Audio input format:** command events or a raw transcript (OQ-067), and which phrase list is
   the single source (OQ-069).
