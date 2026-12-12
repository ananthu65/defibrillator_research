# Rule engine: status of each rule

One row per rule, in report (display) order. **Status:** `pending` (not built), `built` (code
exists), `tested` (built and covered by the scenario tests). Every rule is also `pending` in
`configs/rules.yaml` until the supervisor approves its definition, and it is not counted until
then (D-043).

**The whole engine (2026-11-24, Increment 28):** every rule is built and tested, video (R1–R8), audio
(A1–A8, R7/A6) and the procedure order (S1), on one merged timeline. All are `pending` in
`configs/rules.yaml`; A8 and S1 are also held back in the demo (OQ-076, OQ-064). Since the GT procedure
document (2026-12-11, D-133): "charging" and "applying gel" are compulsory (A9, A10, D-134) and the shock
command is removed (A5, D-135). Since 2026-12-12 the defibrillator's charging tone is a compulsory step,
rule A11, from Sanjeevan's charging-tone classifier (D-139). A combined
scenario matrix (`tests/test_rule_engine_combined.py`, 22 scenarios) checks that every mistake is
reported by exactly one rule. The design policies, including D-128 to D-132, are in
[supervisor_briefing.md](supervisor_briefing.md#the-design-policies); every open question for the
supervisor, Sanjeevan and Ananth is in
[one list](supervisor_briefing.md#4-every-open-question-in-one-list).

**Branch `feature/rules-without-regions` (D-138):** R1 and R8 are switched off (not evaluated, not
reported). R2, R3, R4 and R6 don't check their region-dependent parts: a direct-evidence Pass stays a Pass
flagged `region_not_checked` (overall Incomplete), a missing or wrong-place step there stays Unable to
Verify. The rows below describe the rules with the freeze lifted.

Shared steps used by every rule: P-014 (rule decision ladder) and P-008 (what a missing event
means). Failure codes are listed in [anomalies.md](anomalies.md).

**Paddle tags (A-027):** under the team's working definition (A-027), `first_paddle_*` means the apical paddle and `second_paddle_*` the sternal paddle. The names give identity only; whenever a
rule needs "first" or "second" in time, it computes it from the event times (`paddle_order`,
D-118). Untested on reversed-order recordings.

**Without a shock time (D-121, Increment 18):** R3, R4 and R6 still judge the part that needs none.
- If that part shows a mistake, it is a Fail on the rule's own evidence: R3 `missing` (nothing
  placed while both zones were visible to the end), R4 `not_pressed` (placed, and no press while
  both paddles were visible to the end).
- **R6 never fails without a shock time:** "removed after the shock" means nothing without a
  shock, and a shock off screen can't be ruled out. It is Not evaluable because of R5, naming any
  removal or placement seen.
- **No firm placement observed (R3's step), and R3 not passing by inference:** R4 and R6 are Not
  evaluable because of R3, never `not_pressed` or `missing` (D-119), with or without a shock time.
  When R3 passes by inference from the shock on screen (D-102), R4 keeps its inferred pass and R6 is
  judged normally against the shock time.
- Otherwise the rule is Not evaluable because of R5, and its reason names what was checked.

**Procedure order (D-120, D-123):** `configs/rule_engine/procedure_order.yaml` gives every step's
expected position and the owner of each order relation (validated at load; Increment 20). It is
NOT clinically approved (OQ-062). Since 2026-12-11 its source is the Ground-Truth Procedure Sequence v1.0
(D-127, D-133), with "charging" and "applying gel" compulsory (A9, A10, D-134) and no shock command (D-135). S1
"Procedure order" (built in Increment 27, pending) judges the relations no other rule owns, derived per
recording from the observed steps (D-126, OQ-078); A7 owns the audio pairs.

**Audio (D-122, D-125):** the audio rules read Sanjeevan's command events. A missing command can
fail only inside stated clear-audio intervals; otherwise it is Unable to Verify. Until stop,
start, "charging", "applying gel" and an unambiguous continue are detected (OQ-009), A4, A8, A9, A10 and R7/A6 give
Unable to Verify.
- **Restart near the shock:** while Sanjeevan's detector merges continue, resume and start into
  `resume_compressions_command`, a restart said within about the cross-modal tolerance (1.0 s) of the
  shock stays unresolved (D-125, P-011). R7/A6 then gives Unable to Verify even when the learner was
  correct. A separate start command and word timestamps are the top-priority requests to Sanjeevan
  (`upstream_requirements.md`).

**Wrong-place Fails (D-128, 2026-11-24):** a wrong-order or wrong-time Fail also claims the step
was not done in the right place, so it needs clear evidence where the right place was; otherwise
Unable to Verify, `correct_occurrence_unseen`. Applied to every audio rule (A1–A4, A7, A8, A9, A10, R7/A6)
and every video rule (R1, R2, R3, R4, R6, R8); the windows are in pathways.md ("D-128 and D-129
across the rules"). **D-129:** R3 `placed_after_shock` and R4 `before_placement` with the shock
confirmed on the screen as an inference source are Unable to Verify, `contradictory`. **D-130,
D-132:** a Pass that rests on an absence (A8, R1, R2, R6, R8) needs that window clear or in view;
R5's Pass is only flagged (`second_shock_not_ruled_out`), since a second shock is a data anomaly.

| Rule | Logic in plain words | Events and key times used | Decision points | Failure codes | Increment | Status | Waiting on |
|---|---|---|---|---|---|---|---|
| **R1** Gel applied twice | Gel once on each placement zone (either order) before the paddles are placed (D-109, D-110). The first placement is the earliest firm placement of either paddle, by time; if the other paddle's placement is unknown and could have been earlier, a Pass whose gel may follow it is Unable to Verify, `placement_time_unknown` (D-118). Gel only after the first placement → `after_placement`. Past the 9d gate, per zone: both gelled → Pass, one → `applied_once`, neither → `missing`, unknown → Unable to Verify. Before it, the tag-count proxy: separate tags against the zones' visibility in the gel phase (D-113, A-026). Period unset → `timing_not_checked` | gel applied tags, per-zone gel applications (past the 9d gate), the gel regions, first placement, zone visibility in the gel phase | P-038, P-037, P-024, P-007 | `after_placement`, `applied_once`, `missing`, `outside_time_period` | 17 | **implemented** (Increment 17); pending until the supervisor confirms its definition | OQ-016 (period), OQ-021 (more than twice), OQ-018 (9d settings, gap) |
| **R2** Second paddle taken after the first is placed | The paddle taken first (by time, whichever it is) is placed firmly before the other paddle is taken (D-051, D-118). A sternal-first learner handling one paddle at a time passes; only R8 reports the order. Sternal taken first with its placement unknown → Unable to Verify, `placement_time_unknown`. Both taken within `simultaneous_window_seconds` → `simultaneous`, whichever is named first. A first take deduced from a placement is flagged `take_order_from_placement` | each paddle's take and firm placement (`paddle_order`); zone coverage between the two takes; derived placements past the gate | P-032, P-012, P-007 | `simultaneous`, `taken_before_first_placed`, `first_placement_not_observed` (D-097) | 11 | **implemented** (Increment 11); pending until the supervisor confirms its definition | OQ-022 |
| **R8** Apical before sternal | Apical placed before sternal, judged only when both placements are observed. With one zone visible, Unable to Verify, `one_zone_in_view`: no inference, because the first-placement tag is the apical placement under the team's working definition (A-027, D-116); a missing placement gives Unable to Verify, `placement_missing` (D-058); the apical-first fallback gives an assumed result that blocks an overall Pass (D-060) | apical and sternal placements (derived ones past the gate), zone coverage over the placement phase (D-099) | P-015, P-012, P-007 | `wrong_order`, `simultaneous` (a parallel placement, with the cause flag shared with R2, D-098) | 12 | **implemented** (Increment 12); pending until the supervisor confirms its definition | OQ-004, OQ-006, OQ-015, OQ-059 |
| **R3** Paddles firmly on chest | Paddles firmly on chest at or before the shock on the screen, or (past the gate) both derived placements before it → Pass – Direct; only after the shock → `placed_after_shock`. Otherwise Pass – Inferred if the shock on screen is confirmed; a paddle removal never infers (D-115). Then no shock time → Not evaluable because of R5; a missing tag fails only if both zones were visible from first paddle taken to the shock (the tag isn't made with one paddle visible, A-019). **Placement timing and presence only** until the chest regions are approved (D-106) | paddles firmly on chest, derived placements, shock time, `inference_sources`, zone coverage over the placement phase | P-035, P-016, P-009, P-007 | `placed_after_shock`, `missing` (D-106; unreachable while the shock is an inference source, OQ-061); `not_in_zone` not produced until OQ-012 | 15 | **implemented** (Increment 15); pending until the supervisor confirms its definition | OQ-012, OQ-022, OQ-061 |
| **R4** Both discharge buttons pressed | Both buttons pressed after the placement (the firm-placement tag, or past the gate the later derived placement) and at or before the shock → Pass – Direct; clearly before the placement → `before_placement`. Otherwise inferred from the shock on screen as for R3; never from a removal (D-115). Then no shock time → Not evaluable because of R5; no press fails `not_pressed` only if both paddles were visible from the placement to the shock (unreachable while the shock is an inference source). Repeated presses undecided (OQ-023) (D-108) | buttons pressed, placement, shock time, `inference_sources`, paddle visibility (regions `apical_paddle`, `sternal_paddle`) | P-036, P-016, P-009, P-007 | `before_placement`, `not_pressed` | 16 | **implemented** (Increment 16); pending until the supervisor confirms its definition | OQ-023, OQ-061 |
| **R5** Shock confirmed on screen | One new shock indication. Since Increment 26 R5 judges only the shock indication: its `preceding_steps` is retired, and each "X before the shock" relation is owned by X's rule (D-123). A missing shock fails only if the screen was visible throughout paddles firmly on chest → paddles removed (D-101) | shock on screen, screen coverage | P-033, P-005, P-007 | `missing` | 13 | **implemented** (Increment 13); pending until the supervisor confirms its definition | — |
| **R6** Paddles removed after shock | Removal after the shock on the screen; within `removal_before_screen_tolerance_seconds` before it counts as at the shock (the screen may lag the discharge, D-105). A removal doesn't prove a shock, so without a shock time R6 is Not evaluable because of R5. Past the gate, a derived placement ending before the shock is also `removed_before_shock`. A missing removal fails only if both placement zones were visible from the shock to the end of the recording. The removal limit is unset (`timing_not_checked`); the answer may be "no limit" (D-103, D-104) | paddle removal, shock time (screen only), derived placements with their end, placement zone coverage after the shock | P-034, P-009, P-024, P-007 | `removed_before_shock`, `missing`, `too_late` (only with an approved limit) | 14 | **implemented** (Increment 14); pending until the supervisor confirms its definition | OQ-016 (limit, or no limit), OQ-057 |
| **A1** Oxygen away | Command given before the shock (not certainly after it: a tie within the cross-modal tolerance or a segment overlap counts, D-125). A missing command fails only within clear-audio intervals (D-122); without a shock time the presence is still judged (D-121). Any time limit is for the supervisor (`oxygen_away_before_shock_seconds`, unset), and the answer may be "no limit" (D-103) | oxygen-away command (Sanjeevan's events, D-125), shock time, clear-audio intervals | P-040, P-024, P-025, P-007 | `missing`, `after_shock` | 21 | **implemented** (Increment 21); pending until the supervisor confirms its definition | OQ-010, OQ-016 |
| **A2** Continue compressions | Command given in the preparation stage, before the shock. A2 owns only "continue before the shock"; after stand clear is A7's, before stop is A4's (D-027). A resume phrase is resolved by its segment's position (P-011, D-125); one overlapping the shock is Unable to Verify | continue command (Sanjeevan's events, including resolved "resume"), shock time, clear-audio intervals | P-041, P-011, P-007 | `missing`, `wrong_stage` | 22 | **implemented** (Increment 22); pending until the supervisor confirms its definition | OQ-009, OQ-010 |
| **A3** All stand clear | As A1, for "all stand clear" (`stand_clear_before_shock_seconds`, unset) | stand-clear command (Sanjeevan's events), shock time, clear-audio intervals | P-040, P-024, P-025, P-007 | `missing`, `after_shock` | 21 | **implemented** (Increment 21); pending until the supervisor confirms its definition | OQ-010, OQ-016 |
| **A4** Stop compressions | Command after "continue" (D-027) and before the shock. No continue observed → Not evaluable because of A2 (D-121); stop and continue in one segment → not ordered. Stop-to-shock limit unset (timing not checked) | stop command, continue command, shock time, clear-audio intervals | P-041, P-024, P-025 | `missing`, `after_shock`, `wrong_order` | 22 | **implemented** (Increment 22); pending until the supervisor confirms its definition | OQ-009, OQ-010, OQ-016, OQ-076 |
| ~~**A5** Shock command~~ | **Removed 2026-12-11 (D-135):** the GT procedure has no spoken shock command. Built in Increment 23 (P-042, withdrawn) | — | — | — | — | removed | — |
| **R7** Compressions restarted promptly | The restart command: the earliest start (or a resume phrase resolved after the shock) not certainly before the shock (D-025). R7 owns only shock → restart; removal → restart is S1's. Start only before the shock → `before_shock`, only with clear audio from the shock to the end (else Unable to Verify, D-122). A continue/resume left unresolved near the shock → Unable to Verify, naming the likely cause (merged command, segment timing). Shock-to-restart limit unset (timing not checked). No shock time (the screen only, never the removal, D-115) → Not evaluable because of R5 | start command, resolved resume commands, shock time, clear-audio intervals | P-043, P-011, P-024, P-025 | `missing`, `before_shock`, `too_late` | 24 | **implemented** (Increment 24); pending until approved | OQ-016, OQ-009 |
| **A6** Start or resume compressions promptly | The same check as R7, reported under A6 (D-044) | as R7 | as R7 | as R7 | 24 | **implemented** (as R7); pending until approved | as R7 |
| **A7** Command order | Only the audio–audio relations A7 owns in `procedure_order.yaml` (the GT order: oxygen away → stand clear → continue → charging → "applying gel" → stop → start); A2 → A4 stays A4's. The minimum set of misplaced commands (plan section 4): any occurrence in the right place counts; ties and one-segment pairs are not ordered; missing commands left out; optional steps checked only if said. Unseen commands (unclear audio, low confidence, unresolved continue/resume) → `order_partially_checked`; a misplacement they could remove, or one with unclear audio, is Unable to Verify. Fewer than two commands → Unable to Verify. No `depends_on` (D-123) | the audio commands, the procedure order, clear-audio intervals | P-045, P-025, P-011 | `wrong_order` | 26 | **implemented** (Increment 26); pending until approved | OQ-062, OQ-075, OQ-077 |
| **A8** Pre-shock pause | "Stop CPR" to the end of the pause within **5 s** (approved, D-016), judged on the shortest and longest possible pause (D-125): uncertain → Unable to Verify (`timing_uncertain`). A Fail needs clear audio over the pause (D-128); a Pass needs clear audio from the latest continue (or the start) to the stop (D-130). The end event is a config value (`end_event`): start (the restart, as approved; default) or shock (OQ-076). The restart is the same one R7 judges. No shock time → Not evaluable because of R5; no stop → because of A4; no restart → because of R7 | stop command, continue command, restart (start anchor), shock time | P-044, P-012, P-024, P-025 | `pre_shock_pause` | 25 | **implemented** (Increment 25); pending until approved | OQ-009, OQ-015, OQ-076 |
| **A9** Charging | "Charging" said before the shock (D-134; compulsory since the GT procedure document). As A1: A9 owns only CHARGE → R5; its place after continue and before the gel phase is A7's and S1's. No time limit exists, so none is checked | charging command (Sanjeevan's events), shock time, clear-audio intervals | P-047, P-024, P-025 | `missing`, `after_shock` | GT update | **implemented** (2026-12-11); pending until approved | OQ-009, OQ-015 |
| **A10** Applying gel | "Applying gel" said before the shock, while the gel is applied (D-134). As A9; it owns GELCMD → R5. Whether it overlaps the gel in time is not checked (the gel phase has no order inside) | "applying gel" command, shock time, clear-audio intervals | P-047, P-024, P-025 | `missing`, `after_shock` | GT update | **implemented** (2026-12-11); pending until approved | OQ-009, OQ-015 |
| **A11** Charging tone | The defibrillator's charging tone heard before the shock on the screen (GT step 5, D-139); a classifier, not speech, so A9 stays the spoken word. A11 owns only TONE → R5; its place after "Charging" and before the gel phase is S1's (`scoped: false`: not in A7's command scope). Any tone not certainly after the shock → Pass. **Never a Fail while the shock is on the screen** (the shock shows the device was charged): a tone only after the shock, or none with clear audio → Unable to Verify, `contradictory`; low confidence → `low_confidence_evidence`. Without a shock time: Not evaluable because of R5, or `missing` if no tone and the audio was clear throughout | charging tone (`charging_sound`, Sanjeevan's `tone_detect_V1`; no confidence score), shock time, clear-audio intervals | P-049, P-020, P-025 | `missing` (no shock time only) | GT update | **implemented** (2026-12-12); pending until approved; approved in the demo | OQ-081, OQ-080, OQ-015 |
| **S1** Procedure order | The order of the whole procedure on the relations no other rule owns, derived per recording: the transitive reduction of the order over the observed steps, minus other rules' relations, so a relation bridging a missing or unseen step is still judged once (OQ-078). The minimum set of misplaced steps (as A7); a step also misplaced on another rule's relation is left to that rule. D-128 for each reported step; unseen steps → `order_partially_checked` | every step's events, the procedure order, region visibility and clear-audio intervals | P-046, P-025 | `wrong_order` | 27 | **implemented** (Increment 27); pending, and held back in the demo until OQ-064 | OQ-062, OQ-064 |

## What is built so far (Increments 0–17, with 9a to 9d)

Everything every rule will rely on is built and tested:
- **Preparation:** P-002 to P-005.
- **Coverage:** P-006 to P-008.
- **Procedure context:** P-009 to P-013.
- **Rule outcome and shared checks:** `RuleOutcome`, plus P-019 to P-025 (the steps of the rule
  ladder, Increment 6).
- **Rule registry and runner:** P-026 (Increment 7). Every rule is evaluated in dependency order;
  pending rules are reported as pending, A6 reuses R7, and a crashing rule is recorded as
  `engine_error` (D-063).

- **Overall result:** P-017 (Increment 8). With every rule pending, the overall result is
  "Incomplete: rules not yet approved for R1, R2, …, R7/A6, A7, A8".
- **JSON report and command line:** P-027 (Increment 9). `python -m rules.run --events <file>`
  writes the report. Its structure, and every result, flag and code the feedback module may
  receive, are in the versioned [output contract](output_contract.md) (D-070).
- **Event counts and paddle identity:** P-005 (Increment 9a, D-071). An event expected once that
  appears more than once, or a swapped paddle identity, is flagged for review. It is never a
  Fail by itself. A rule may fail on a repeated action only once the supervisor decides that it
  is a mistake (OQ-021 to OQ-023).
- **Annotation export and audit:** P-028 and P-029 (Step 9b, D-074). The rule engine reads the
  CVAT backups through its own exporter. Records contain every tag, the duration and zone
  visibility. A separate audit lists annotation problems for review. The training pipeline is
  untouched.

- **Derived per-paddle placements:** P-031 (Step 9c, D-081, D-086 to D-089). The exporter derives
  `apical_paddle_placed` / `sternal_paddle_placed` from the annotated boxes. When the annotators
  didn't tag a first placement and both paddles went on together, they are flagged
  `possible_parallel_placement`.

**For R2 and R8:** R8 may use derived placements only after Arnikan has reviewed the validation
report of the final export, and recorded that export and its settings (the gate, D-088). A
possible parallel placement is enough for R2 and R8 to Fail with `simultaneous` once the gate is
approved (D-091).

**On the annotations so far (D-118):** Step 9c's settings are uncalibrated placeholders (OQ-018),
and its placements reach the engine only past the gate. Until both are settled, R8 has no direct
evidence on the annotations, in any view, and R2 can't detect a parallel placement.

- **Annotation adapter:** P-001 and P-030 (Increment 10). Exporter records become timelines with
  a header (duration, analyses run, zone coverage and visible intervals). Results are marked as
  development data. A zone visible for only part of the recording is judged per time window
  (D-092). For example, a placement expected while the zone was out of view gives Unable to
  Verify, never a Fail. Derived placements reach the engine only past the gate (D-088).

- **Shock time only from the screen (D-093):** without a shock seen on the screen there is no
  shock time, and shock-dependent rules are Not evaluable. A paddle removal never stands in for
  the shock, and there is no fallback (D-115). Which rules each camera view can check:
  [camera_angle_evidence.md](camera_angle_evidence.md) (interim).
- **Screen coverage for R5 (D-094):** a missing shock on screen while the screen is out of view is
  Unable to Verify, never Fail.
- **R2 (Increment 11, P-032):** implemented and tested. It reports "pending" until it is approved
  in `rules.yaml`.

- **R8 (Increment 12, P-015):** implemented and tested; pending until the supervisor confirms its
  definition. A parallel placement fails **both R2 and R8** with `simultaneous`, each carrying the
  cause flag `possible_parallel_placement`, so the feedback can explain that one action caused
  both (D-098; one or two mistakes: OQ-059).

- **R5 (Increment 13, P-033):** implemented and tested; pending until the supervisor confirms its
  definition. Since Increment 26 it judges only the shock indication (its preceding steps are
  retired, D-123).

- **R6 (Increment 14, P-034):** implemented and tested; pending until the supervisor confirms its
  definition. A removal is judged against the shock on the screen; it doesn't prove a shock
  (D-104). The removal limit is unset, so a Pass is flagged `timing_not_checked`.
- **"No limit" (D-103):** a clinical value can record an approved `no_limit: true`. The rule then
  passes fully on presence and order. `null` still means "not decided yet".
- **R3/R4 inference sources:** a setting in `rules.yaml`: the shock on the screen only (D-115).
  R3/R4 themselves are Increments 15-16.

- **R6 screen delay (D-105):** R6 tolerates a removal shortly before the shock appears on the
  screen, with its own placeholder setting `removal_before_screen_tolerance_seconds` (0.5 s).
- **R3 (Increment 15, P-035):** implemented and tested; pending until the supervisor confirms its
  definition. It checks placement timing and presence only until the chest regions are approved
  (OQ-012, D-106).

- **No inference from the paddle removal (D-115, 2026-10-19):** a removal doesn't show that a
  shock was delivered, so it is neither a shock time nor an R3/R4 inference source. R3/R4 infer only
  from the shock on the screen; while it is listed, R3's `missing` and R4's `not_pressed` can't be
  reached (OQ-061).
- **R4 (Increment 16, P-036):** implemented and tested; pending until the supervisor confirms its
  definition. The exporter and adapter now give each paddle's visibility (D-108).

- **Derived gel applications (Step 9d, P-037):** the exporter derives a gel application per zone
  from the `learner_hand` and zone boxes, with each zone's status and its own gate (D-111, D-112).
  It needs a re-export with exporter version 3.
- **R1 (Increment 17, P-038):** implemented and tested; pending until the supervisor confirms its
  definition. Gel once on each zone, before the placement (D-109, D-110); per zone past the 9d
  gate, the tag-count proxy before it (D-113).

All 16 rules still report "pending" (R1 to R6 and R8 are implemented but not yet approved). On
the interim annotation data the engine gives Incomplete, marked as development data. Next: the
audio rules, A1 and A3 (Increment 18).
