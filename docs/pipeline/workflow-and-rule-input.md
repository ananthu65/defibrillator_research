# Pipeline workflow and rule-engine handover

20 October 2026, after merging PR #7. Pipeline integration lead: Ananth.
This is a proposed handover grounded in existing code; it does not approve
clinical rules, detection methods, thresholds or marking policy.

## Message for Arnikan

> Our pipeline will give your engine one synchronized recording at a time as
> UTF-8 JSON containing `header` and `events`. Events follow `schemas.event.Event`
> version 1 and the agreed canonical vocabulary. The header gives recording ID,
> camera, duration, analyses actually run and known coverage/visibility. We handle
> model outputs, clock alignment and detection deduplication upstream. Your engine
> handles clinical context, inference, rule decisions and the overall result. In
> Python we will call `assess(events, config, header=header)` and preserve the full
> `rules.render.report()` output. Raw video, boxes or transcript text alone are
> not the input clinical-event timeline.

Draft for the user to share; no external message has been sent.

## Workflow and responsibility

```mermaid
flowchart TD
    I[Recording and session manifest] --> V[Video detection and event processing]
    I --> A[ASR and audio command events]
    V --> T[Synchronization and timeline assembly]
    A --> T
    T --> H[Header and Event records]
    H --> R[Arnikan: clinical context, inference, rules and overall result]
    R --> S[Score aggregation when marking policy is supplied]
    R --> F[Feedback and recommendations]
    S --> O[Assessment report and application integration]
    F --> O
```

| Stage | Lead / our involvement | Deliverable |
| --- | --- | --- |
| Intake/preprocessing | Ananth | Recording/stream IDs, duration, media properties, extraction, offsets and stage states |
| Video detection | Ananth; other members supply Faster R-CNN/RT-DETR adapters | Frame/time/class/box/confidence records with model provenance |
| Visual event processing | Ananth; meanings agreed with Arnikan | Validated action observations, persistence/deduplication and visibility evidence |
| ASR/audio commands | Sanjeevan; we specify/integrate interfaces | Timestamped transcript and command events, confidence meaning and audio coverage |
| Timeline synchronization/assembly | Ananth | One recording/camera's aligned header/events and traceable evidence IDs |
| Clinical interpretation/criteria | Arnikan; we call his existing engine | Context, inference, rule outcomes, overall result and detailed report |
| Numerical scoring | Proposed pipeline component; policy/lead to agree | Mark breakdown after agreement on weights, partial credit and incomplete/critical-result handling |
| Feedback/recommendations/app | Sanjeevan under existing allocation; we integrate API/report | Evidence-linked explanations and actual displayed/downloadable results |
| Integration/research evaluation | Shared, coordinated through pipeline | Reproducible development sessions and later reference-assessment comparisons |

We coordinate interfaces, rather than taking over others' modules. Reuse
Arnikan's preparation, coverage, procedure context and overall-decision policy.
His overall result is distinct from a numerical score.

## Input file and fields

Use [rule_input.synthetic.json](examples/rule_input.synthetic.json), a synthetic
interface example with invented times/confidences, not a participant recording
or an expected correct procedure. The envelope is:

```json
{
  "header": {
    "recording_id": "SYNTHETIC_SESSION_LL",
    "camera_angle": "LL",
    "duration_seconds": 60.0,
    "analyses_run": {"video": true, "audio": true},
    "coverage": {"modality:video": "unknown", "modality:audio": "unknown"},
    "visibility": {}
  },
  "events": []
}
```

The linked full example adds a synthetic audio command and on-screen event.
An empty event list has no emitted observations; it does not explain whether an
analysis ran. That distinction is in the header and pipeline status manifest.
There is no separately versioned input-envelope schema today: the header is
validated by `TimelineHeader`, and each event carries version 1. Changes to these
meanings require explicit agreement/versioning, not an invented new wrapper.

### Header

| Field | Handover convention |
| --- | --- |
| `recording_id` | Unique recording ID; event `metadata.task_id`, when present, matches it |
| `camera_angle` | One video angle per current engine invocation, such as LL/LS/T |
| `duration_seconds` | Positive recording duration on the chosen common clock |
| `analyses_run` | Which video/audio analyses completed; failed/disabled branches are not successful |
| `coverage` | Explicit `covered`, `not_covered`, or `unknown` per supported modality/source/region scope |
| `visibility` | Supported region keys and sorted, non-overlapping visible intervals in seconds |
| `flags` | Only flags already supported by the engine, not arbitrary pipeline states |

Example visibility: `"region:screen": [[10.0, 22.0]]` means that interval was
observably visible, not the entire recording. Omit unknown interval maps; `[]`
asserts no visible interval and requires evidence.

Current engine behavior: without a more specific coverage declaration,
`analyses_run: true` becomes modality coverage. Our adapter should explicitly
send `unknown` for modality/region coverage that has not been established.
Completing inference does not establish all-target visibility or clear audio.
Never declare coverage merely from a missing detection. An authored placement-zone
polygon, intentionally retained under occlusion, does not prove actual visibility.

Detailed failed/disabled/partial states, offsets and raw-evidence indexes belong
in our session/run manifest; the current header rejects unknown fields. Partial
processing needs an agreed mapping; do not silently call a partial run complete.

### Each event

| Field | Requirement |
| --- | --- |
| `schema_version` | 1 |
| `event_id` | Unique, stable, traceable to source evidence |
| `event_name` | Agreed canonical vocabulary name; explicit mappings retain original source labels |
| `start`, `end` | Finite aligned seconds, `0 <= start <= end`; a point has equal times |
| `source` | Runtime `video` or `audio`; `annotation` is the separate development path |
| `confidence` | 0-1 with interpretation in `metadata.confidence_kind`, not clinical correctness |
| `evidence_type` | Agreed `direct`/`inferred` meaning; inferred requires `metadata.inferred_from` |
| `camera_angle` | Video camera label; usually null for audio |
| `metadata` | Recording/stream ID, original frame/time, producer/model/checkpoint/config, evidence references and relevant transcript text |

Rules use `start` for order/timing. Agree utterance-start versus other command
timing conventions with Sanjeevan/Arnikan; do not substitute end time silently.
Preserve original times and offsets; apply offsets once upstream. Do not mix
different participants/recordings or independently started cameras in one list.
The current engine accepts one video angle per assessment; multiview is later.

Audio names: `oxygen_away_command`, `continue_compressions_command`,
`stand_clear_command`, `stop_compressions_command`, `shock_command`,
`start_compressions_command`. These remain provisional. The existing ambiguous
source label `resume_compressions_command` is resolved by Arnikan's context
relative to the shock; audio detection should not guess that phase independently.

Video events use the vocabulary's action observations; `object_visible:*` is
deliberately unused as clinical evidence. Do not rename the seven detection classes
or CVAT tags to achieve canonical mapping; retain originals in provenance.
Confirm `first_paddle_placed` semantics: upstream wording says first by time, while
latest A-027/D-118 distinguish the tag's apical identity from chronology. Agree
that meaning with Arnikan before production emission.

## What each member supplies

**Our workstream:** session manifest and synchronized input; raw video observations
with frame/time/original class/box/coordinate system/image size/confidence/model;
validated temporal events and deduplication; visibility evidence; merged header
and events; saved input/output artifacts. JSONL is a proposed internal storage
format for large raw frame outputs, not another format Arnikan must parse.

One real action spanning many frames should not become many actions. Retain
genuine repetitions rather than merging them to satisfy an expected rule count.
Box presence alone does not establish firm contact, button pressing or gel
application. Identify supported actions, proxies needing review/validation and
unsupported actions needing another method or manual evidence. Annotation-derived
placement/gel algorithms are candidate references, not validated performance on
model predictions. Derived evidence must retain its method/supporting references
and an agreed evidence type; do not present a proxy as direct proof.

**Sanjeevan:** timestamped transcript segments (`start`, `end`, `text`, documented
optional confidence) and command `Event` records; recording/audio identity and
clock origin/offset; ASR/config/confidence interpretation; failed/unavailable/unclear
audio information; vocabulary/matching/repetition behavior and sample outputs.
The current command converter requires confidence even though transcript schema
allows it absent; do not substitute 1 for missing confidence. Agree stop/shock/start
coverage in addition to the baseline's three phrase classes. Charging sound remains
a separate currently unused observation, not proof of delivered shock. For feedback,
consume detailed flags/reasons and retain pending/demo/development indications.

**Arnikan:** confirm header/event/vocabulary acceptance and representative output;
own clinical meanings, inference, coverage-based decisions, dependencies, approved
policies and rule results; continue audio/combined-order/checklist work. Pipeline
integration must not approve pending definitions or duplicate his logic.

## Existing CLI and Python integration

Already supported by the standalone rule engine:

```powershell
& 'data/tools/yolo-prep-venv/Scripts/python.exe' -m rules.run --events docs/pipeline/examples/rule_input.synthetic.json --output data/outputs/rule_input.synthetic.report.json
```

This is only an interface demonstration. `metadata.synthetic` is descriptive;
the engine does not automatically turn it into a demo/development flag. Keep the
synthetic files out of learner assessment. Normal config keeps all rules pending.

Equivalent current Python interface:

```python
from rules.config import load_rules_config
from rules.coverage import TimelineHeader
from rules.engine import assess
from rules.render import report
from rules.run import load_timeline

config = load_rules_config()
events, raw_header = load_timeline("docs/pipeline/examples/rule_input.synthetic.json")
header = TimelineHeader.from_dict(raw_header, regions=tuple(config.engine.regions))
rule_report = report(assess(events, config, header=header))
```

Preserve the rich report in a compatible pipeline report extension, including
overall result, per-rule kind/status/failure code/evidence/timestamps/flags,
excluded evidence, context, configuration and demo/development indications. Its
`report_version` is currently 13, separate from event version 1. A flattened shared
`RuleResult` list loses some structured information.

`pipeline.run --events` currently reads only a JSON event list; it does not accept
this envelope/pass its header yet. Adding that is our next implementation task.
Do not confuse this working standalone example with completed pipeline integration.

## Build order and completion checks

1. **Agree/exercise the interface.** Validate the synthetic file; agree names,
   command timing, coverage meaning and confidence ownership. No clinical approvals.
2. **Integrate header/full report.** Keep existing event-list fixtures compatible;
   support session/combined input, actual branch states and explicit offsets. Check
   recording/camera/time validation, offset-once, missing audio and unknown coverage.
   Reuse `rules/` validation and decisions.
3. **Preserve raw model evidence and implement validated event processing.** Add
   frame/box tracking and references, persistence/repetition policy, actual visibility
   and observation-to-action methods. Swap detector variants without changing the
   rule contract; integrate Sanjeevan's real outputs.
4. **Integrate scoring/feedback/app.** Obtain marking weights/partial marks/critical
   policy and incomplete-result handling before numerical totals. Preserve Arnikan's
   overall decision. Connect the app to the public pipeline/report API.
5. **Validate a development recording end to end.** Inspect detections, events,
   coverage, rules and feedback separately; expand to validation sessions and later
   the agreed reference/final-test evaluation. Reserve test recordings during tuning.

These stages can progress alongside model comparisons and clinical approval.
The historical annotation exporter still needs adaptation/review for the corrected
owner-selected Checked ALL/GT dataset; its defaults are not the approved final export.

Verification on 20 October: the complete synthetic example was accepted by the
existing `rules.run` CLI (exit 0), producing report version 13 with 16 pending
entries and overall `incomplete`. No clinical configuration or runtime code was
changed. This verifies format acceptance, not detection or clinical accuracy.

References: [shared contracts](../contracts.md),
[Arnikan's upstream requirements](../rule_engine/upstream_requirements.md),
[canonical vocabulary](../../configs/rule_engine/vocabulary.yaml),
[output contract](../rule_engine/output_contract.md).
