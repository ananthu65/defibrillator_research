# The defibrillation procedure we assess

The single reference for the order of steps the rule engine follows. The machine-readable source is
[configs/rule_engine/procedure_order.yaml](../../configs/rule_engine/procedure_order.yaml); a test
(`tests/test_rule_engine_docs.py`, ProcedureDocMatchesOrder) fails if the steps or their order here
differ from it.

## Source and status
- **Source:** the **Ground-Truth Procedure Sequence document v1.0** (11 December 2026), written from the
  lecturer's ground-truth video (D-127, D-133). It is the single reference for the sequence; a step is
  added or changed only after a re-review of the GT video. The original ARTS proposal is the source of each
  rule's definition.
- **Where the engine differs from the GT document, by decision (D-133):**
  - GT step 11, the **second paddle placed firmly**, is not a step: the first firm placement (step 9
    here) and both paddles firmly on the chest (step 11) are the placement steps.
- **Decided from the GT document (2026-12-11):** "charging" and "applying gel" are compulsory (D-134,
  rules A9 and A10); the shock command is not part of the procedure (D-135, A5 removed); "chest" is
  compulsory in "Continue chest compressions" (D-136, an upstream requirement for the phrase list).
- **Decided 2026-12-12:** the defibrillator's **charging tone** (GT step 5) is a compulsory step, from
  Sanjeevan's charging-tone classifier, reported by rule A11 (D-139, answers OQ-074).
- **Status:** **NOT clinically approved.** `approved_by` is null until the medical supervisor confirms
  the order (OQ-062).
- **How the order is checked:** each "X before Y" relation has one owner (D-123). The rule that
  already checks it owns it; A7 owns the other audio pairs; S1 "Procedure order" (built in Increment
  27, pending) judges the relations no other rule owns, derived per recording from the observed steps,
  so a relation across a missing or unseen step is still judged once (D-126, OQ-078). No step is optional
  now; the config can still mark a step optional (checked for its position only when present).

## Steps
"Step" is the ID used in `procedure_order.yaml`. Evidence: audio (Sanjeevan's command events, D-125),
video (the camera), or both. "Best angle" refers to the camera views in
[camera_angle_evidence.md](camera_angle_evidence.md); audio steps come from the audio track in any
view. Steps sharing a number happen together (an interchangeable group): neither is checked against
the other.

| # | Step | What | Evidence | Canonical event(s) | Rule | Compulsory | Best angle | Can be inferred | Open questions |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `A1` | "Free flowing oxygen away" | audio | `oxygen_away_command` | A1 | compulsory | — | no | OQ-077 |
| 2 | `A3` | "All stand clear" | audio | `stand_clear_command` | A3 | compulsory | — | no | OQ-077 |
| 3 | `A2` | "Continue chest compressions" ("chest" compulsory, D-136) | audio | `continue_compressions_command` (or a resolved resume command) | A2 | compulsory | — | no | OQ-077 |
| 4 | `CHARGE` | "Charging" | audio | `charging_command` | A9 (D-134) | compulsory | — | no | — |
| 5 | `TONE` | The defibrillator's charging tone | audio (a classifier, not speech) | `charging_sound` | A11 (D-139) | compulsory | — (piloted on LS audio only) | no | OQ-081 |
| 6 | `R1` | Gel phase: gel on both placement zones | video | `gel_applied`, `apical_gel_applied`, `sternal_gel_applied` | R1 | compulsory | LS (both zones in view) | no | — |
| 6 | `GELCMD` | Gel phase: "Applying gel", said while applying it | audio | `gel_announcement_command` | A10 (D-134) | compulsory | — | no | — |
| 7 | `A4` | "Stop" | audio | `stop_compressions_command` | A4 | compulsory | — | no | OQ-076 |
| 8 | `R2A` | First paddle taken (by time, D-118) | video | `first_paddle_taken`, `second_paddle_taken` | R2 | compulsory | LS | no | — |
| 9 | `PLACE` | First paddle firmly on the chest | video | `first_paddle_placed`, `apical_paddle_placed`, `sternal_paddle_placed` | R2, R8 | compulsory | LS (both zones in view) | no | — |
| 10 | `R2B` | Second paddle taken | video | `first_paddle_taken`, `second_paddle_taken` | R2 | compulsory | LS | no | — |
| 11 | `R3` | Both paddles firmly on the chest | video | `paddles_firmly_on_chest` | R3 | compulsory | LS | yes, from the shock on screen (D-102) | OQ-061 |
| 12 | `R4` | Both buttons pressed | video | `both_paddle_buttons_pressed` | R4 | compulsory | LS, T | yes, from the shock on screen (D-102) | OQ-061 |
| 13 | `R5` | Shock delivered on the screen | video | `shock_delivered_on_screen` | R5 | compulsory | LS (T partly) | no | — |
| 14 | `R6` | Paddles removed after the shock | video | `paddles_removed_after_shock` | R6 | compulsory | LS | no | — |
| 15 | `R7` | "Start" | audio | `start_compressions_command` (or a resolved resume command) | R7/A6 | compulsory | — | no | OQ-076 |

Steps 8 to 14 are the shocking actions, one video sequence (confirmed by Arnikan, 2026-11-24). The
paddle steps come from the paddle order, by time, never from the tag names (A-027, D-118).

## Position unknown
None. The shock command, whose place among the shocking actions was unknown, is not part of the
procedure since D-135. A future step can be placed here, with its known relations and the pairs left
unknown in `procedure_order.yaml` (the config's `unknown` list).

| Step | What | Evidence | Canonical event(s) | Rule | Known relations | Open questions |
|---|---|---|---|---|---|---|

## How the whole engine judges this procedure
Every step is judged by its own rule (the "Rule" column), video and audio in one timeline. Each "X
before Y" relation has exactly one owner, so one mistake is reported once (D-123):

| Relation | Judged by |
|---|---|
| R1 → PLACE (gel before the paddles) | R1 |
| R2A → PLACE → R2B (the paddle taken first placed before the other is taken) | R2 |
| R3 → R5; R3 → R4 → R5 | R3; R4 |
| R5 → R6 (removed after the shock) | R6 |
| A1, A2, A3, CHARGE, GELCMD → R5 (said before the shock) | A1, A2, A3, A9, A10 |
| TONE → R5 (the charging tone before the shock) | A11 |
| A2 → A4 (continue before stop); A4 → R5 | A4 |
| R5 → R7 (restart after the shock) | R7/A6 |
| Every other pair of spoken commands | A7 (the command order); the charging tone is not a command (`scoped: false`, D-139) |
| Everything else | S1 (the procedure order) |

**S1, per recording (D-126, D-131):** S1 takes the observed steps, keeps the order between neighbouring
observed steps, and drops every relation another rule owns. With every step observed, as in the
lecturer's video, that leaves charging → the charging tone, the tone → gel phase, gel phase → stop, stop → first paddle taken, second
paddle taken → both firmly on the chest, and removal → start. When a step is missing or unseen, the
relation that bridges it is still judged once. A step S1 finds out of place that another rule already
reports (for example gel after the placement, R1's) is left to that rule.

**Evidence policies** ([supervisor_briefing.md](supervisor_briefing.md#the-design-policies)):
- a step "in the wrong place" fails only if the right place was clearly observed (D-128);
- a tag that contradicts the confirmed shock is Unable to Verify, "contradictory" (D-129);
- a Pass that rests on something not happening needs that window clearly observed (D-130, D-132);
- ties within the window (0.5 s in one modality, 1.0 s between audio and video) are not ordered, and
  any occurrence in the right place counts.

## Flowchart
Audio steps are rounded, video steps square. The gel phase is one box,
and inferable steps are marked.

```mermaid
flowchart TD
    A1(["1 Oxygen away"]) --> A3(["2 All stand clear"]) --> A2(["3 Continue compressions"])
    A2 --> CHARGE(["4 'Charging' (A9)"]) --> TONE(["5 Charging tone (A11)"])
    subgraph GEL["6 Gel phase (together, no order inside)"]
        R1["Gel on both zones (R1)"]
        GELCMD(["'Applying gel' (A10)"])
    end
    TONE --> GEL --> A4(["7 Stop CPR"])
    subgraph SHOCKING["Shocking actions (one video sequence)"]
        R2A["8 First paddle taken"] --> PLACE["9 First paddle firmly on chest"] --> R2B["10 Second paddle taken"]
        R2B --> R3["11 Both firmly on chest (may be inferred)"] --> R4["12 Both buttons pressed (may be inferred)"]
        R4 --> R5["13 Shock on screen (LS)"] --> R6["14 Paddles removed"]
    end
    A4 --> R2A
    R6 --> R7(["15 Start CPR"])
    classDef audio fill:#e8f0fe,stroke:#3b6fd8
    classDef video fill:#eef7ee,stroke:#3a8a3a
    classDef audioOptional fill:#e8f0fe,stroke:#3b6fd8,stroke-dasharray: 5 5
    classDef unknown fill:#fff4e5,stroke:#c77700,stroke-dasharray: 3 3
    class A1,A3,A2,A4,R7 audio
    class CHARGE,TONE,GELCMD audio
    class R1,R2A,PLACE,R2B,R3,R4,R5,R6 video
```

## Open questions about the procedure
Each question shows what the engine does until it is answered. Every open question, about the
procedure or anything else, is in one table in [open_questions_summary.md](open_questions_summary.md).

| Question | Why it is open | Until it is answered |
|---|---|---|
| **The charging-tone classifier, OQ-081:** every tone run with its times, a score, and where the audio could be heard? | The classifier reports only the first run of the tone and no confidence; the pilot is LS audio only | A11 passes on any tone before the shock and never fails while the shock is on the screen (D-139); a null confidence is a placeholder (OQ-080) |
| **A8, OQ-076:** is the pre-shock pause stop → start (the approved definition, 5 s) or stop → shock? | In this order the whole shocking process lies between stop and start | Stop → start (`end_event: start` in `rules.yaml`); A8 is built, pending, and held back in the demo. A change is one config value |
| **The opening commands, OQ-077:** must oxygen away, stand clear and continue be in exactly this order? | The GT video shows one correct order; the COACHED sequence puts "continue" first | Strict (steps 1 → 2 → 3), as in the GT document. If they may swap, they become an interchangeable group in the config |
| **The complete order, OQ-062:** does the medical supervisor confirm it? (OQ-063: which steps may swap; OQ-064: is S1 its own checklist item?) | The GT document is the project's reference, but not a clinical approval | The GT order is used, marked NOT clinically approved (`approved_by: null`). Only the gel and "applying gel" have no order between them. S1 is built and held back |
| **The accepted phrases, OQ-065:** which wordings count for each command? | The GT wording is exact ("Free flowing oxygen away", "Stop", "Start"); the detector's list is Sanjeevan's | "Chest" is compulsory in "Continue chest compressions" (D-136); the rest provisional |

**Answered from the GT document (2026-12-11):** the shock command is not part of the procedure (OQ-075,
D-135); "charging" and "applying gel" are compulsory (OQ-072, OQ-073, D-134). **2026-12-12:** the
charging tone is a compulsory step, rule A11 (OQ-074, D-139).

**A8 on a lecturer-like timeline** (synthetic, Increment 25; segment-timed commands judged on the
shortest and longest possible pause, D-125): stop 10–11 s, paddles taken 11.5 and 12 s, firmly on the
chest 13 s, shock on the screen 14 s, removal 15 s, start 17–18 s.

| A8 end event | Pause | A8 |
|---|---|---|
| start (stop → restart, the approved definition) | 6–8 s | Fail `pre_shock_pause` |
| shock (stop → the shock on the screen) | 3–4 s | Pass |

## When the order changes
Change `procedure_order.yaml` (see [audio_integration_plan.md](audio_integration_plan.md) section 11)
and this document together; the docs test fails until they match.
