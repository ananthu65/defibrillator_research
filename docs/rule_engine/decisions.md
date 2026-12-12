# Rule engine: decision log

Every decision about how the rule engine assesses a recording, with its reason and status.
Written for readers who do not read code; technical detail is in [methods.md](methods.md).

- **Status:** `approved` (final), `interim` (in use until a final decision), `undecided`
  (the system uses a safe interim behaviour, and the question is open in
  [open_questions.md](open_questions.md)).
- **Decided by:** Arnikan, team, supervisor, or "agent proposal approved by Arnikan".
- **IDs are stable.** A decision that is changed gets a new entry that names the one it
  replaces; old entries are not edited.

Related registers: [open questions](open_questions.md) (OQ), [assumptions](assumptions.md) (A),
decision points (P) in [decision_flow.yaml](decision_flow.yaml) and [pathways.md](pathways.md).

---

## Assessment policy

### D-001 Any mistake fails the procedure; no severity levels
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** If any rule fails, the overall result is Fail. There are no severity levels, so
  "Critical Error" is never used to grade a mistake.
- **Reason:** Defibrillation is life-critical. A missed verbal safety command is as serious as a
  missed physical step.
- **Alternatives considered:** Severity levels and a "Critical Error" class (in an early AI
  proposal), rejected.
- **Affects:** all rules; overall policy P-017; Increment 8.

### D-002 Every rule is always evaluated
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** All rules are checked, even after one fails.
- **Reason:** Feedback needs a result for every step, not just the first mistake.
- **Alternatives considered:** Stop at the first failure (rejected).
- **Affects:** all rules; rule ladder P-014; Increment 7.

### D-003 One mistake is reported once
- **Date / by / status:** 2026-10-10 · Arnikan · approved; **wording superseded by D-119**
  (2026-10-20): the policy rests on evidence, not on counting
- **Decision:** If a rule cannot be judged because something it depends on is missing (for
  example, no confirmed shock), it reports "not evaluable because of X" instead of a second
  Fail.
- **Reason:** Repeating one mistake as several failures would overstate it in the feedback.
- **Affects:** all shock-dependent rules, A7; P-014; Increments 6–7.

### D-119 Dependencies rest on evidence: a step fails only on its own evidence
- **Date / by / status:** 2026-10-20 · Arnikan · approved. **Supersedes the wording of D-003.**
- **Decision:** A mistake in one step is never used as evidence of a mistake in another step. A step fails only when its own evidence shows a mistake. If it cannot be judged because a step it depends on failed or was not observed, it is reported as 'Not evaluable because of X', and every part of it that can still be judged is checked.
- **Reason:** the policy is about evidence, not about counting mistakes. A rule's result says
  what its own evidence shows; a missing or failed step it depends on is named, never repeated
  as a second failure, and never hides the parts that can still be checked.
- **Parallel placement (OQ-059):** R2 and R8 both failing for a parallel placement now follows
  directly from the policy, because each rule has its own evidence (R2: the other paddle taken
  before the first was placed; R8: the apical paddle not placed first). It is no longer an
  exception to a counting rule (D-098). The shared cause flag stays, so the feedback can say one
  action caused both.
- **Checked against every built rule (2026-10-20):** see progress.md. Where a rule marks the whole
  rule not evaluable although part of it could still be judged, it is reported to Arnikan and
  not changed yet.
- **Affects:** every rule; P-014, P-019; D-027, D-056, D-098; OQ-059.

### D-120 The procedure is one combined flow of audio and video steps
- **Date / by / status:** 2026-10-20 · Arnikan · approved
- **Decision:** the procedure is ONE combined flow. Audio and video steps follow a fixed relative
  order: every step has a defined position relative to every other step. Any mistake, in any step
  or in the order, fails the procedure. The audio rules (A1–A8, R7/A6) are not a separate system:
  they run in the same engine, over the same merged timeline, in the same evaluation order as the
  video rules, and use the same procedure context (shock time, placement times, phases, coverage).
- **The order is config:** "X before Y" relations (a precedence graph), so steps can later be
  grouped as interchangeable without code changes. The draft follows the ARTS proposal (Figure 2
  and the audio command sequence) and is **NOT clinically approved** (OQ-062, OQ-063).
- **Plan:** [audio_integration_plan.md](audio_integration_plan.md).
- **Affects:** every rule; the new rule S1 "Procedure order"; A7. **Related:** D-119, D-121 to D-124.

### D-121 Partial-result convention: judge every part that can be judged
- **Date / by / status:** 2026-10-20 · Arnikan · approved
- **Decision:** a rule with several parts reports:
  - **Fail** if any part that can be judged shows a mistake;
  - otherwise, if a part can't be judged because a step it depends on failed or wasn't observed,
    **Not evaluable because of X**, with the parts that were checked named in the reason and
    evidence;
  - otherwise **Pass**.
- **Applies D-119.** It settles the open item on R3, R4 and R6 (progress.md, 2026-10-20): without
  a shock time they still judge the part that needs none (R3: whether the paddles were placed;
  R4: the press and its order against the placement; R6: whether the paddles were removed, never
  as evidence of a shock, D-115). Applied in the plan's Increment 18.
- **Corrected on 2026-11-09 (Arnikan's review of Increment 18):** two shock-free Fails used one
  step's mistake as evidence for another, against D-119:
  - **R6 never fails without a shock time:** "removed after the shock" means nothing without a
    shock, and a shock off screen can't be ruled out. It is Not evaluable because of R5, naming
    any removal or placement seen.
  - **No firm placement observed (R3's step):** R4 and R6 are Not evaluable because of R3, never
    `not_pressed` or `missing`, with or without a shock time; those would follow from R3's missing
    placement. **Only when R3 doesn't pass** (Fail or Unable to Verify): when the shock is on screen
    and R3 is Pass – Inferred (D-102), R4 keeps its inferred pass and R6 is judged normally against
    the shock time (Arnikan, 2026-11-09).

  Kept: R3 `missing` when nothing was placed while the zones were visible to the end; R4
  `not_pressed` when the paddles were placed and stayed visible to the end with no press.
- **Affects:** R3, R4, R6 and every audio rule; P-014.

### D-122 Audio coverage: without clear-audio intervals a missing command is unknown
- **Date / by / status:** 2026-10-20 · Arnikan · approved
- **Decision:** a missing command can Fail only inside an interval where the audio was clear
  (the header's `region:audio` intervals). Without such intervals its coverage is **unknown**, so
  the result is Unable to Verify, never Fail. Audio not run → not covered.
- **Upstream:** Sanjeevan is asked to provide the clear-audio intervals (OQ-068).
- **Affects:** A1–A8, R7/A6, S1; P-007, P-008.

### D-123 One owner per order relation
- **Date / by / status:** 2026-10-20 · Arnikan · approved
- **Decision:** every "X before Y" relation of the procedure order is judged by exactly one rule.
  The existing rules keep the relations they already check (R1, R2, R3, R4, R6, R8, and the
  planned A1–A5, R7/A6). A7 owns the remaining audio–audio pairs, and a new rule, **S1
  "Procedure order"**, owns every remaining pair.
  - **One step may break two relations** owned by different rules. Each rule then fails on its
    own evidence (D-119); no relation is judged twice.
  - **R5's `preceding_steps` is retired** (each X → R5 pair is owned by X's rule), and **A7's
    `depends_on` is removed** (the dependency step would block a whole rule, against D-119).
    Both are applied in the plan's increments.
  - **Order check:** the misplaced steps are the minimum set whose removal leaves the rest
    consistent. Ties between equal solutions are reported as one ordering mistake between the
    steps involved, never broken arbitrarily.
  - **Cross-modal tolerance:** `cross_modal_tolerance_seconds` = 1.0 s (placeholder, A-002) for
    audio–video comparisons.
- **Affects:** R5, A7, S1; P-019.

### D-124 A command-recognition adapter for raw transcripts (fallback)
- **Date / by / status:** 2026-10-20 · Arnikan · approved; **deferred, not built** (D-125,
  2026-11-09): it is built only if the input format changes. The engine keeps no phrase list of
  its own
- **Decision:** the audio input may be command events (preferred) or a raw transcript (OQ-067).
  An input adapter, `rules/adapters/transcript.py`, turns a transcript into the same command
  events and is skipped for command events, so the engine core doesn't change. Command detection
  stays Sanjeevan's area; the adapter is only a fallback.
  - **Phrases** are config with provenance (several phrasings per command). Matching uses
    normalisation and fuzzy matching with placeholder thresholds. **Single-word phrases (for
    example "shock", "discharge") are matched exactly, never fuzzily.**
  - **Ambiguous phrases** are resolved by context (as "continue CPR" by the shock) or flagged,
    never guessed. Below the confidence threshold a match is not evidence and never absence
    (D-010). Word timestamps are used where available.
  - **Non-standard phrasing:** `lenient` (a near-match gives Unable to Verify, flagged) until the
    supervisor decides; `strict` counts approved phrases only (OQ-066).
  - **Unrecognised speech** is kept for review, never dropped. It contains what learners said,
    so it is data: it is written only under the gitignored `data/` folder and never committed.
- **Affects:** the audio input path; P-001.

### D-125 The audio input is Sanjeevan's command events
- **Date / by / status:** 2026-11-09 · Arnikan · approved (the Step 0 re-sync of the audio plan)
- **Decision:**
  - **The input:** the command events produced by Sanjeevan's pipeline (Whisper →
    `detect_commands`, the shared `Event` schema) are THE audio input. The engine reads them and
    never imports `audio/`. This answers OQ-067; Sanjeevan is to confirm it is final.
  - **The transcript adapter** (Increment 19, D-124) is deferred, not built: it is a fallback only
    if the input format changes. The engine keeps no phrase list of its own.
  - **The single phrase list** is `configs/pipeline.yaml` (Sanjeevan's). This answers OQ-069.
    Strict or lenient phrasing (OQ-066) becomes a question about his matching.
  - **Segment-timed audio** (today's events carry the Whisper segment's start and end):
    - an order is broken only when one event is certainly after the other;
    - commands in the same segment are not ordered;
    - time limits are judged on the shortest and longest possible durations, with Unable to
      Verify, flag `timing_uncertain`, in between.

    Built in Increment 18.
  - **Charging as a step** is an open question for the supervisor and Sanjeevan (OQ-070).
  - **Six requests to Sanjeevan** are in `upstream_requirements.md`. The top priority is the
    missing commands (stop, shock command, start, unambiguous continue); until they are detected,
    A4, A5, A8 and R7/A6 give Unable to Verify.
- **Applied to command resolution (Increment 22, 2026-11-24):** a continue/resume phrase is resolved by
  its whole segment: continue only when the segment is certainly before the shock, start only when
  certainly after, beyond the cross-modal tolerance. Otherwise it stays unresolved (P-011). Before, the
  segment's start time and the 0.5 s window decided, so a segment overlapping the shock could be
  resolved wrongly.
- **Affects:** every audio rule, S1; the audio input path. **Related:** D-120 to D-124.

### D-126 S1 owns only relations no other relation implies
- **Date / by / status:** 2026-11-24 · Arnikan · approved. **Answers OQ-071** (option B).
- **Decision:** at load time, S1 "Procedure order" owns only relations that are not implied by any
  other relation (the closure of every other relation: other rules' and S1's own). A relation with an
  intermediate step has no owner. It is judged through the relations that imply it, so each mistake
  is judged by exactly one rule, and S1 never reads rule results. Only the default owner is reduced:
  explicit owners keep their relations, and A7 keeps its audio pairs.
- **On the interim order (D-127):** S1 keeps 5 relations: charging → gel phase (CHARGE→R1), gel phase → stop (R1→A4), stop → first paddle taken (A4→R2A), second paddle taken → both firmly on the chest (R2B→R3), removal → restart (R6→R7). 67 relations are
  implied and have no owner. (6 before 2026-11-24, when the suggested A5→R4 was dropped.)
- **Affects:** S1 (Increment 27), `rules/procedure.py`, P-039. **Related:** D-123.

### D-127 Interim procedure order from the lecturer's ground-truth video
- **Date / by / status:** 2026-11-24 · Arnikan · approved as the interim order; **NOT clinically
  approved** (`approved_by: null`), pending the supervisor's confirmation (OQ-062). **Answers OQ-070**
  (charging is a step, optional).
- **Decision:** the order in `procedure_order.yaml` comes from the lecturer's ground-truth video,
  reported by Arnikan on 2026-11-24:
  - A1 oxygen away → A3 all stand clear → A2 continue compressions → charging → the gel phase → A4
    stop CPR → the paddle taken first → the first firm placement → the paddle taken second → R3 both
    firmly on the chest → R4 buttons → R5 shock on the screen → R6 removal → R7/A6 start CPR.
  - **The gel phase:** R1 (gel on both zones, as R1 defines) and the spoken "applying gel", which is
    said while the gel is applied. They are an interchangeable group with no order between them,
    after charging and before stop.
  - **Opening order:** it reverses the proposal's "continue → stand clear"; A7 follows the config.
  - **The shock command (A5):** the lecturer said none. Only A4 → A5 (A7) and A5 → R5 (A5's own
    rule) are kept, as in the proposal. A5 against every shocking action (R2A, PLACE, R2B, R3, R4)
    stays unknown (OQ-075). **Corrected 2026-11-24 (Arnikan):** the suggested A5 → R4 was removed. The
    shocking actions are one video sequence: first paddle taken → first paddle firmly on the chest →
    second paddle taken → both firmly on the chest → both buttons pressed (may be inferred, D-102) →
    shock on the screen (LS) → paddles removed.
  - **Readable form:** [procedure.md](procedure.md), kept in sync with the config by a docs test.
  - **Two optional steps:** new vocabulary entries `charging_command` and `gel_announcement_command`
    (additive; placeholder names until Sanjeevan confirms them). If present, a step must be in the
    right place (A7 or S1 checks it); if absent, nothing is reported missing. There is no presence
    rule yet (OQ-072, OQ-073).
- **Applied by config only** (plan section 11), apart from the S1 change of D-126.
- **Affects:** `procedure_order.yaml`, the vocabulary, `engine.yaml` (audio region, expected counts),
  A7, S1. **Open questions:** OQ-062, OQ-072 to OQ-077.

### D-004 Never blame the learner for missing data
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** A rule fails only when the evidence clearly shows the mistake. Missing or
  unclear evidence gives "Unable to Verify".
- **Reason:** A camera or microphone failure must not count against the learner.
- **Affects:** all rules; P-008; D-007, D-008, D-010.

### D-019 Verbal command failures fail the procedure
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** A missing or wrong verbal command (A1–A8, R7) fails the procedure exactly like a
  missed physical step.
- **Reason:** Follows from D-001; the commands are safety steps.
- **Affects:** A1–A8, R7; P-017.

### D-042 What "Unable to Verify" means overall is undecided
- **Date / by / status:** 2026-10-10 · Arnikan · undecided
- **Decision:** When no rule fails but at least one is Unable to Verify, the overall result is
  either Fail or "faculty review". This is one setting (`unable_to_verify_outcome`), currently
  unset.
- **Reason:** It is a study-method decision for the supervisor.
- **Affects:** P-017; Increment 8. **Open question:** OQ-002. **See also:** D-056 ("not
  evaluable" counts as Unable to Verify).

### D-043 Rules not yet approved are reported but not counted
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** A rule whose definition is not approved appears in the report as "pending". It
  has no Pass or Fail of its own.
- **Affects:** all rules; P-014, P-017. **Refined by:** D-055 (a pending rule prevents an
  overall Pass).

### D-055 The overall result can be Pass only if every rule was evaluated
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** If any rule is pending (not yet approved), the overall result is **incomplete
  ("rules not yet approved")**, never Pass. A Fail in an evaluated rule still makes the overall
  result Fail, because any mistake fails (D-001).
- **Reason:** A Pass must mean every step was checked. Ignoring pending rules could make a
  procedure pass with steps that were never assessed.
- **Alternatives considered:** Pending rules not counted at all, so the overall result could
  be Pass (D-043 as first written), rejected.
- **Affects:** all rules; P-017; Increment 8.

### D-062 Unchecked timing prevents an overall Pass
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:** A rule result flagged `timing_not_checked` or `limit_not_approved` stays a Pass
  at rule level. The overall result, however, cannot be Pass: it is **incomplete** ("timing not
  checked for R7"), the same as a pending rule (D-055).
- **Reason:** A Pass must mean every step was fully checked. A missing clinical limit means one
  part of a step was never assessed.
- **Affects:** every timed rule (R1, R6, R7/A6, A4, A5, A8); P-017, P-024; Increment 8.

### D-103 "No limit" is a decision, recorded like an approved value
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** a clinical value record in `configs/rules.yaml` can state **`no_limit: true`**
  (with `value: null`), with the same provenance and approval fields as an approved value
  (`approved_by`, `approved_on` or `date_pending`, `source`).
  - **Approved no limit:** the rule checks presence and order and **passes fully**. It is not
    flagged `timing_not_checked`, and the result says "no time limit applies (approved)".
  - **Unapproved no limit** (no `approved_by`) is not used, like an unapproved value (D-061):
    `timing_not_checked` and `limit_not_approved`.
  - **`null` still means "not decided yet"** (D-062): timing not checked, and no overall Pass.
  - **Validation:** `no_limit` must be true or false; `no_limit: true` with a value is an error;
    an approval needs a value or `no_limit: true`; a value or `no_limit` needs a source.
  - **Where the answer may be "no limit":** R6 (shock → paddles removed), and any time limit
    for A1 (oxygen away) and A3 (stand clear). No record exists for A1 and A3 yet.
- **Reason:** "no limit applies" is a clinical answer, not a missing one. Without a way to record
  it, a rule with no time limit could never pass fully.
- **Affects:** P-024; R6, A1, A3 and every timed rule; the output contract (v7,
  `configuration.timing_limits` gains `no_limit`). **Open question:** OQ-016.

### D-065 Timeline anomalies prevent an overall Pass
- **Date / by / status:** 2026-10-14 · Arnikan · approved (the list and its place: D-069)
- **Decision:** When the timeline has a timeline-level anomaly from the review list
  (`review_anomalies` in `engine.yaml`), the overall result can never be Pass:
  - **a Fail stays Fail**, but is flagged `timeline_needs_review`, with the anomalies listed;
  - **otherwise the result is Incomplete**, "the timeline needs review (…)".
- **The list:** `unknown_labels_present`, `multiple_shocks` and `mixed_evidence_sources` (D-069).
- **Affects:** P-017; Increment 8. **See also:** D-069.

### D-069 Review anomalies: all three, checked before the Unable-to-Verify setting
- **Date / by / status:** 2026-10-14 · agent proposal approved by Arnikan · approved
- **Decision:**
  - **(a) The list:** `review_anomalies` contains all three timeline anomalies:
    `unknown_labels_present`, `multiple_shocks` and `mixed_evidence_sources`.
  - **(b) The order:** with no Fail, a review anomaly makes the overall result Incomplete. It is
    checked **before** the Unable-to-Verify setting.
- **Reason:** If `unable_to_verify_outcome` is later decided as Fail, and the anomaly were
  checked after it, a data problem such as two shocks could fail a learner. Placing it in the
  Incomplete step means a data problem never becomes the learner's Fail (D-004).
- **Affects:** P-017; `engine.yaml: review_anomalies` (no longer undecided). **Resolved:**
  OQ-044.

### D-071 Event counts and paddle identity are checked, never a Fail by themselves
- **Date / by / status:** 2026-10-14 · Arnikan · approved (the values are placeholders; the
  effect on the overall result is OQ-046)
- **Decision:** Preparation (P-005) checks two things.
  - **Expected counts:** the number of confident events of each canonical event is checked
    against `engine.yaml` `expected_counts` (`exactly`, `at_least`, `at_most` or `unlimited`).
    - Exactly 1: both paddles taken, first placement, apical and sternal placements, removal,
      shock on screen.
    - Unlimited: every command.
    - Undecided, so not checked: gel, buttons pressed, paddles firmly on chest. These are tied
      to the supervisor's repeated-actions questions OQ-021, OQ-022, OQ-023.
    - Every value is a placeholder.
    - A count outside its range raises `count_violation`, naming the event, the expected and
      found counts, and the event IDs.
  - **Paddle identity:** two or more apical placements and no sternal placement, or the
    reverse, raises `paddle_identity_conflict`.
  - **Possible duplicates:** for an event limited to one, an extra event within
    `simultaneous_window_seconds` of another is marked "possibly the same incident detected
    twice".
- **Effect:** never a Fail by itself; nothing is removed or merged. A rule may fail on a
  repeated action only once the supervisor decides that the repetition is a mistake. The
  proposal that both codes block an overall Pass, extending the D-069 list, is OQ-046. Until
  it is answered, both are in `review_anomalies`, and that setting is marked undecided.
- **Reason:** A repeated one-off event (two shocks, two removals) or a swapped paddle identity
  usually means a detection or annotation problem. A rule using such data could give a wrong
  result without anyone noticing.
- **Affects:** P-005, P-017; Increment 9a. **Assumption:** A-018. **Open questions:** OQ-046,
  OQ-021, OQ-022, OQ-023.

### D-072 Count anomalies block an overall Pass; no events at all is a missing event
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:**
  - `count_violation` and `paddle_identity_conflict` are review anomalies (`review_anomalies`,
    now decided). With either, the overall result is never Pass: a Fail stays Fail, flagged
    `timeline_needs_review`, and any other result is Incomplete, checked before the
    Unable-to-Verify setting, as for the other review anomalies (D-069).
  - A-018 is confirmed: no confident event at all is a missing event, decided by the coverage
    step and the rules, and never a count violation.
- **Reason:** A repeated one-off event or a swapped paddle identity means the evidence may be
  wrong. The result must then be reviewed rather than passed, but a data problem must never
  fail a learner.
- **Affects:** P-005, P-017; `engine.yaml` `review_anomalies`. Extends D-069 and D-071.
  **Resolved:** OQ-046.

### D-066 Results from annotation data are marked as development data
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:** When any rule result carries `annotation_coverage_assumed` (an annotation
  timeline, A-001, D-035), the overall result is marked as development data, not a real
  assessment (`development_data`). The result itself is still computed, so the rules can be
  tested.
- **Affects:** P-017, P-018; Increments 8 and 10.

### D-067 The overall result explains itself
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:** The overall result lists:
  - the rules that decided it: every Fail, or every incomplete rule with its reason, or every
    unverified rule;
  - every named mistake (each Fail with its failure code and rule title);
  - R7 and A6 as one entry (D-044);
  - the policy step or setting that decided it, including any undecided setting (for example
    `unable_to_verify_outcome = None (undecided, OQ-002)`).
- **Affects:** P-017, P-018.

### D-068 No rule evaluated is Incomplete
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:** A config with no rules to evaluate (for example every rule disabled) gives
  **Incomplete**, flagged `no_rules_evaluated`, never Pass.
- **Affects:** P-017.

### D-056 "Not evaluable" counts like Unable to Verify in the overall result
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** A rule result "not evaluable because of X" is treated like Unable to Verify by
  the overall policy (D-042). It never makes the overall result Pass.
- **Reason:** The step was not checked. Its cause (X) is judged by its own rule, on its own
  evidence (D-119).
- **Affects:** P-017; Increment 8. **Open question:** OQ-002.

### D-057 Approved inference applies when direct evidence is missing, not only weak
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** For rules with an approved inference (R3, R4 via P-016), the inference is
  checked when direct evidence is **missing** as well as when it is weak, **before** the
  coverage step decides what the missing evidence means.
- **Reason:** The proposal's inference is for "insufficient" direct evidence, and a single
  camera often cannot see placement or button presses at all.
- **Affects:** R3, R4; P-014, P-016.

### D-102 R3/R4 inference from removal follows the proposal despite an observed contradiction
- **Date / by / status:** 2026-10-17 · Arnikan · approved (the supervisor is asked in OQ-060);
  **withdrawn by D-115** (2026-10-19): R3/R4 no longer infer from the removal. The "follows the
  proposal" attribution was not verified; the inference came from the brief.
- **Decision:** the proposal lets a confirmed paddle removal (`paddles_removed_after_shock`)
  support Pass – Inferred for R3 and R4, as the shock on the screen does. Both sources are
  kept, **although in the videos paddles are sometimes removed without a successful shock**.
  - **A setting:** the list is `configs/rules.yaml` R3/R4 `parameters.inference_sources`
    (`[shock_delivered_on_screen, paddles_removed_after_shock]`). R3 and R4 (Increments 15-16)
    read it. Changing the list needs no code change.
  - **The risk:** R3/R4 may be Pass – Inferred when no successful shock happened (A-021).
  - **Why the risk is bounded:** the overall result can never be Pass then. R5 is Fail
    (`missing`, the screen was visible) or Unable to Verify (the screen was not visible).
- **Reason:** the proposal is the agreed definition. The contradiction is raised with the
  supervisor rather than settled by the engine.
- **Affects:** R3, R4; P-016. **Assumption:** A-021. **Open question:** OQ-060.

### D-044 R7 and A6 are one check reported under two IDs
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** "Restart compressions promptly" is implemented once and reported as both R7
  and A6.
- **Affects:** R7, A6; Increments 2 and 21.

---

### D-128 A wrong-place Fail needs clear evidence over the window of the correct occurrence
- **Date / by / status:** 2026-11-24 · Arnikan · approved
- **Decision:** a wrong-order or wrong-time Fail claims two things: the step was observed in a wrong
  place, **and** it was not done in the right place. The second claim is an absence, so it needs
  clear evidence (stated clear audio, D-122, for audio; visibility for video) over the window where
  a correctly placed occurrence would have had to be. Otherwise the result is Unable to Verify: the
  correct occurrence may have happened but not been observed.
- **First case:** R7/A6 `before_shock` (the Increment 24 review fix, 2026-11-24): a start heard only
  before the shock fails only if the audio was clear from the shock to the end of the recording.
- **Applied (Increment 26 review, 2026-11-24):** the audio rules, through one helper that asks the
  same question as `missing` over the window (clear audio and no low-confidence command):
  - A1, A3, A5 `after_shock` and A2 `wrong_stage`: from the start of the recording to the shock;
  - A4 `after_shock`: from the first continue (or the recording start) to the shock; A4
    `wrong_order` (stop before continue): from the continue to the shock (the recording end
    without a shock time);
  - A7: for each command reported, from its latest observed required predecessor to its earliest
    observed required successor (the recording start or end where none).
- **Extended (2026-11-24, Arnikan, after the agent's audit):** the video rules and the timing Fails,
  with the windows below. Every withheld Fail is Unable to Verify, flagged
  `correct_occurrence_unseen`, with the window in the reason and the timestamps:
  - R1 `after_placement`: gel absent with clear evidence (both zones in view) from the recording start
    to the first placement; R1 `outside_time_period`: from the first application up to the period;
  - R2 `taken_before_first_placed`: the first paddle's zone in view from its take to the other take;
  - R3 `placed_after_shock`: both placement zones in view from the first paddle taken to the shock;
  - R4 `before_placement`: both paddles in view from the placement to the shock (the recording end
    without a shock time);
  - R6 `removed_before_shock`, derived placement only: that paddle's zone in view from its exit to the
    shock (the removal-tag case is unchanged: nothing absent is claimed); R6 `too_late`: both zones in
    view from the shock up to the limit;
  - R8 `wrong_order`: the apical zone in view from the start of the placement phase to the sternal
    placement;
  - A8 `pre_shock_pause`: clear audio over the pause (stop to the end event), since an unheard earlier
    restart or later stop would shorten it; R7/A6 `too_late`: clear audio from the shock to the restart.
- **Reason:** "Never blame the learner for missing data" applies to the absence inside a
  wrong-place claim as much as to a missing step.
- **Affects:** A1–A5, A7, R7/A6; the video rules once their gaps are fixed; P-040 to P-045.

### D-129 R3 and R4 against the shock inference: contradictory, not Fail
- **Date / by / status:** 2026-11-24 · Arnikan · approved
- **Decision:** the proposal fails R3 and R4 only when "the approved inference conditions are not
  satisfied". With the shock confirmed on the screen, an inference source for both (D-102):
  - R3 `placed_after_shock` → Unable to Verify, flagged `contradictory`;
  - R4 `before_placement` → Unable to Verify, flagged `contradictory` (as R4 already does for a press
    only after the shock).
  The tag and the shock contradict each other, so neither is taken as the truth. Without a confirmed
  shock as an inference source, the Fails stay, subject to D-128.
- **Replaces:** the earlier "direct evidence of the mistake comes before the inference" for these two
  codes (Increments 15 and 16).
- **Affects:** R3 (P-035), R4 (P-036).

### D-130 An A8 Pass needs clear audio before the stop
- **Date / by / status:** 2026-11-24 · Arnikan · approved
- **Decision:** an A8 Pass claims compressions did not stop earlier than the observed stop. That is
  an absence, so a Pass requires clear audio (and no low-confidence stop) from the latest observed
  continue before the stop (the recording start if none) to the observed stop. Otherwise Unable to
  Verify, flagged `correct_occurrence_unseen`, with the window in the reason and timestamps.
- **Reason:** an uncertain result never becomes a Pass. An unheard earlier stop would make the real
  pause longer than the one measured. D-128 covers the Fail side (an unheard earlier restart or later
  stop would make it shorter).
- **Affects:** A8 (P-044). Other Passes that rest on an absence were audited (progress.md, 2026-11-24);
  their gaps are not fixed yet.

### D-131 S1 derives its relations per recording from the observed steps
- **Date / by / status:** 2026-11-24 · Arnikan · approved. **Answers OQ-078.** Refines D-126 (option B).
- **Decision:** per recording, S1's relations are the transitive reduction of the procedure order
  restricted to the observed steps, minus every relation another rule owns. A relation that bridges
  a missing or unseen step is then S1's unless another rule owns it, so it is judged once.
- **One rule per mistake (agent proposal, confirmed by Arnikan 2026-11-24):** a step S1 finds misplaced that also breaks,
  in every occurrence, a relation another rule owns is left to that rule and named in S1's reason.
  Without it, the gel applied after the placement would fail R1 (R1 → placement) and S1 (gel after
  stop) for one action (D-119).
- **Correction to OQ-078's example (accepted by Arnikan 2026-11-24):** "charging" said after "stop" is
  A7's relation (both are audio commands), so A7 catches it; the bridge S1 catches is cross-modal.
- **Affects:** S1 (P-046, Increment 27).

### D-132 Passes that rest on an absence need clear evidence too (extends D-130)
- **Date / by / status:** 2026-11-24 · Arnikan · approved, after the agent's audit of Passes.
- **Decision:** a Pass that also claims something did NOT happen needs that window in view (or the
  audio clear); otherwise Unable to Verify, flagged `correct_occurrence_unseen`, naming the window:
  - R1: the first-placed paddle's zone, from the last counted gel to its placement (it was not placed
    earlier, before the gel);
  - R2: the other paddle, from the first take to the first placement (it was not taken earlier);
  - R6: both zones, from the firm placement to the shock (the paddles were not removed before it);
  - R8: the sternal zone, from the start of the placement phase to the apical placement (it was not
    placed earlier).
- **Exception, R5:** a second shock is a data anomaly, not a learner action. R5's Pass stays and is
  flagged `second_shock_not_ruled_out` when the screen was not in view from the placement to the
  removal (D-101). The flag does not prevent an overall Pass on its own: the overall policy turns
  only pending, assumed and engine-error results and the timing and order flags into Incomplete;
  every other rule flag, like `contradictory` or `derived_placement`, is shown in the report but
  doesn't block a Pass.
- **Affects:** R1 (P-038), R2 (P-032), R5 (P-033), R6 (P-034), R8 (P-015); A8 is D-130.

### D-133 The Ground-Truth Procedure Sequence v1.0 is the source of the procedure order
- **Date / by / status:** 2026-12-11 · Arnikan · approved. **Refines D-127** (same order, now from a
  written source). Still **NOT clinically approved** until the supervisor confirms it (OQ-062).
- **Decision:** the order in `procedure_order.yaml` follows the Ground-Truth Procedure Sequence document
  v1.0 (11 December 2026), written from the lecturer's ground-truth video. Where it differs:
  - **Its step 5, the defibrillator's charging sound:** not a step yet. Sanjeevan is building the
    classifier; the step, its event and any rule are added once it exists (OQ-074).
  - **Its step 11, the second paddle placed firmly:** not a step. The first firm placement (PLACE) and
    "both paddles firmly on the chest" (R3) stay the placement steps.
  - **"Charging" and "Applying gel":** compulsory (D-134). **The shock command:** removed (D-135).
- **Reason:** the GT document is the single reference for the sequence; a step is added or changed only
  after a re-review of the GT video.
- **Affects:** `procedure_order.yaml`, procedure.md, A7, S1.

### D-134 "Charging" and "Applying gel" are compulsory: rules A9 and A10
- **Date / by / status:** 2026-12-11 · Arnikan · approved, from the GT procedure document. **Answers
  OQ-072 and OQ-073.**
- **Decision:** both spoken commands are compulsory steps (no longer optional). Two rules report them,
  as A1 and A3 do (P-047): **A9 "Charging"** and **A10 "Applying gel"**, each said before the shock on
  the screen (A9 owns CHARGE → R5, A10 owns GELCMD → R5). They fail `missing` only with clear audio
  (D-122) and `after_shock` only with clear audio where a correct one would have been (D-128). No time
  limit exists for them, so none is checked. Their place among the other steps stays A7's and S1's.
  Whether "applying gel" overlaps the gel in time is not checked (the gel phase has no order inside).
- **IDs:** A9 and A10 are provisional (OQ-015).
- **Affects:** A9, A10 (new); A7 and S1 (the steps are no longer optional); the demo config (approved).

### D-135 The shock command is not part of the procedure: A5 removed
- **Date / by / status:** 2026-12-11 · Arnikan · approved, from the GT procedure document (it has no
  spoken shock command). **Answers OQ-075.**
- **Decision:** rule A5, its catalogue entry and its step in `procedure_order.yaml` are removed, with
  the relations and "unknown" positions that came with it. The event name `shock_command` stays in the
  vocabulary (existing entries are not changed), unused by any rule. `shock_command_tolerance_seconds`
  stays in `rules.yaml`, unused. Decision point P-042 is withdrawn.
- **Affects:** A5 (removed), A7, S1, `procedure_order.yaml`; the rule count (17 → 18 with A9 and A10).

### D-136 "Continue chest compressions": "chest" is compulsory in the wording
- **Date / by / status:** 2026-12-11 · Arnikan · approved. **Answers part of OQ-065** (the accepted
  phrases).
- **Decision:** the continue command is "Continue chest compressions", as in the GT document; "chest"
  is a required word. The phrase list is Sanjeevan's (`configs/pipeline.yaml`, D-125), so this is an
  upstream requirement: today it lists "continue compressions" only, with strict matching (OQ-066), so
  the GT wording would not be detected. The rule engine keeps no phrase list.
- **Affects:** A2, A7, R7/A6 (continue/resume resolution); upstream_requirements.md.

### D-137 The runtime input is the ARTS observations JSON (arts_master.json), through its own adapter
- **Date / by / status:** 2026-12-11 · Arnikan · approved. **Realises D-117** (the runtime input path).
- **Decision:** the merged output of the object detector, the action model and the audio command detector,
  the ARTS Master JSON (`schema_version: arts-observations-v1.0`, from Ananth), is read by a new input
  adapter, `rules/adapters/observations.py` (P-048). It turns the file into the same events and header as
  every other input, so the engine core and the rules do not change. `python -m rules.run` recognises the
  format itself; the earlier open formats (an event list, or `{header, events}`) still work, and the
  annotation adapter stays the development tool.
  - **Validation first:** the schema and label-vocabulary versions and the timebase (from
    `configs/rule_engine/observations_adapter.yaml`, so a new version is a config change), references to
    streams, models and detections, unique IDs, times; one camera per session (D-032). A problem is a
    `TimelineError("invalid_observations")`: no assessment.
  - **Events:** each entry of `events`, its stream's camera for video, its metadata kept; object
    detections and frames are checked but are not rule evidence.
  - **Times:** taken as given on the session clock; the merge step has already applied the sync offsets
    (recorded in metadata; to confirm, OQ-079).
  - **A null confidence** (today Whisper's commands) gets the placeholder `missing_confidence` (1.0),
    marked `confidence_kind: not_reported` (OQ-080).
  - **Coverage:** `analyzed_ranges_s` says where a model ran, not where a region was in view or the audio
    was clear, so it gives no region coverage (D-122, D-128). The video is stated **unknown** unless a
    region's visibility is given: otherwise "the video analysis ran" would make every region covered and
    could fail a learner for a step the camera never showed. Two optional fields, proposed to Ananth
    (OQ-079), are read when present: `coverage.<video stream>.regions` and
    `coverage.<audio stream>.clear_ranges_s`.
- **Affects:** P-048; `rules/run.py`; upstream_requirements.md.

### D-138 Branch `feature/rules-without-regions`: the region freeze
- **Date / by / status:** 2026-12-11 · Arnikan · approved, **on the branch `feature/rules-without-regions`
  only** (made from `feature/audio-rules`); the main line keeps every region rule.
- **Reason:** the model output (the ARTS Master JSON, D-137) gives no region visibility and no
  paddle-in-zone overlap (OQ-079, OQ-004). Without them the zone rules can't be evaluated, and early steps
  went to review or Unable to Verify. The branch shows the engine on what the models do give.
- **Decision:** a `region_freeze` block in `configs/rule_engine/engine.yaml` switches the region features
  off. **The code stays and stays tested** (the tests run with `RuleEngineConfig.unfrozen()`); deleting the
  block lifts the freeze, nothing else changes.
  - **Rules R1 and R8 are switched off** (not evaluated, not reported): R1 needs the zones or hand-near-zone
    gel (Step 9d), R8 the per-paddle placements from paddle-in-zone overlap (Step 9c).
  - **Frozen regions** (`apical_zone`, `sternal_zone`, `apical_paddle`, `sternal_paddle`, `apical_gel`,
    `sternal_gel`): their coverage is `unknown` whatever the header says, with the new rule flag
    **`region_not_checked`**. `screen` (R5) and `audio` are not frozen.
  - **R2, R3, R4, R6: the region-dependent parts are not checked.** A Pass on direct evidence that also
    rests on something not happening in a frozen region (D-130, D-132) **stays a Pass**, flagged
    `region_not_checked`, its reason saying so. Like an unset time limit (D-062), it keeps the overall result
    from being Pass: it is **Incomplete**, category "region not checked", never review. A step with no
    evidence, or a wrong-place step whose correct place is a frozen region, stays **Unable to Verify**
    (D-128), never a Fail; it is not listed again as incomplete.
  - **Frozen events** (`apical_paddle_placed`, `sternal_paddle_placed`, `apical_gel_applied`,
    `sternal_gel_applied`, the overlap-derived events of Steps 9c and 9d) are set aside in preparation
    (`PreparedTimeline.frozen`), never evidence.
  - **The annotation path is frozen:** the rule-engine annotation exporter, its audit, the annotation adapter
    and `rules.demo --records` refuse to run (exit 2), before reading any file
    (`annotation/rule_engine_freeze.py`).
- **Affects:** R1, R8 (off); R2, R3, R4, R6; P-007, P-008, P-017; the demo scenarios (no R1/R8
  expectations); report version 17.

### D-139 The defibrillator's charging tone is a compulsory step: rule A11
- **Date / by / status:** 2026-12-12 · Arnikan · approved, from the GT procedure document (step 5) and
  Sanjeevan's charging-tone classifier (`tone_detect_V1`). **Answers OQ-074.**
- **Decision:** the charging tone is its own step, **TONE** (event `charging_sound`, provisional), after
  "Charging" and before the gel phase. A new rule, **A11 "Charging tone"**, reports it (P-049); A9 stays the
  spoken word. A11 owns TONE → R5 (the tone before the shock on the screen); its place among the other
  steps is S1's.
  - **Pass:** a tone not certainly after the shock (any one occurrence; no time limit exists for it).
  - **Never a Fail when the shock is on the screen:** a shock shows the defibrillator was charged, so a
    tone not detected before it is a gap in the detection. Unable to Verify: `low_confidence_evidence`
    (D-010); `contradictory` (D-129) for a tone only after the shock, or no tone although the audio was
    stated clear up to the shock; otherwise "audio not clear throughout".
  - **Without a shock time** (D-121): Not evaluable because of R5, except a Fail `missing` when no tone
    was detected and the audio was stated clear throughout the recording (the defibrillator was never
    charged: the rule's own evidence, D-004, D-122).
  - **Not a spoken command:** the step has `scoped: false` in `procedure_order.yaml`, so A7's audio scope
    (the spoken commands) does not claim its relations; S1 owns CHARGE → TONE, TONE → R1 and
    TONE → GELCMD (D-123, D-131). A new optional step key, `scoped` (default true), carries this.
- **Reason:** the GT procedure lists the tone after "Charging"; it is the audible proof the device charged.
  The classifier (V1 pilot, LS audio only) found the tone in 55 of 55 tone files, with a start error of
  0.03 s median and 0.56 s at worst, which supports a Pass and its timing. It gives no confidence score,
  reports only the first run of the tone, missed one file and gave one false YES on a clip, so a missed
  tone is not enough for a Fail while the shock is on the screen.
- **Limits:** a null confidence is a placeholder (`not_reported`, D-137, OQ-080); only the first tone is
  reported, so a false early run hides a later true one (OQ-081).
- **IDs:** A11 is provisional (OQ-015). Approved in the demo config; pending in `rules.yaml`.
- **Affects:** A11 (new), P-049; `rules/procedure.py` (`scoped`); `procedure_order.yaml`; S1; the
  vocabulary (`charging_sound` mapped); the rule count (18 → 19; on `feature/rules-without-regions`, with R1 and R8
  frozen by D-138, 16 → 17 reported).

## Rule definitions

### D-018 Gel: applied twice within the approved period; order versus placement not checked
- **Date / by / status:** 2026-10-10 · Arnikan · approved (the period itself awaits OQ-016);
  **replaced by D-109** (gel before placement) **and D-110** (once on each zone) on 2026-10-17
- **Decision:** R1 passes when gel is applied twice, as two separate applications, within an
  approved time period. Whether gel comes before paddle placement is **not** checked.
- **Reason:** This is the procedure taught. It replaces the proposal document's "gel before
  placement".
- **Affects:** R1; Increment 17. **Open questions:** OQ-016 (the period), OQ-021 (more than
  twice).

### D-109 Gel must be applied before the paddles are placed
- **Date / by / status:** 2026-10-17 · Arnikan · approved. **Replaces D-018's "order versus
  placement not checked".**
- **Decision:** gel must be applied **before** the paddles are placed, because a shock without
  gel harms the patient. A gel application **only after the first placement** (no gel before it)
  is a **Fail `after_placement`** (a new failure code).
  - The first placement is `first_paddle_placed` (the CVAT tag `first_paddle_firmly_on_the_chest`)
    or the earliest per-paddle placement. Without a placement time, `after_placement` isn't judged.
  - A gel tag within `simultaneous_window_seconds` after the placement still counts as before it
    (annotation lag).
- **Reason:** the clinical harm of a shock without gel. It restores the proposal document's
  "gel before placement".
- **Affects:** R1 (P-038). **Replaces:** part of D-018.

### D-110 Gel twice means once on each placement zone, in either order
- **Date / by / status:** 2026-10-17 · Arnikan · approved. **Replaces D-018's "two separate
  applications".**
- **Decision:** to pass, gel must be applied **twice: once to each placement zone**. Sternal is on
  the chest, apical on the left side of the ribs. Either order is fine, and the order between the
  zones is **not** checked.
  - One zone gelled and the other not → `applied_once`. Neither → `missing`.
  - More than two applications stays the supervisor's question (OQ-021); it isn't a mistake for
    now.
  - The time period (`gel_application_period_seconds`) stays unset, so a Pass is flagged
    `timing_not_checked` until the supervisor answers (OQ-016). The answer may be "no limit"
    (D-103).
- **Affects:** R1 (P-038). **Replaces:** part of D-018.

### D-051 R2: second paddle taken only after the first is placed
- **Date / by / status:** 2026-10-10 · Arnikan · approved; **made order-neutral by D-118**
  (2026-10-19): "first" and "second" are by time, whichever paddle it is
- **Decision:** R2 passes when the order is first paddle taken → first paddle placed firmly →
  second paddle taken. "Taken" means the first frame where the paddle is clearly visible.
- **Affects:** R2; Increment 11.

### D-052 New rules R8 (apical before sternal) and A8 (pre-shock pause)
- **Date / by / status:** 2026-10-10 · Arnikan · approved (the final IDs await OQ-015)
- **Decision:** R8 and A8 are added to the rule set, and the proposal's R1 and R2 are
  redefined (D-018, D-051).
- **Affects:** R8, A8; Increments 2, 12, 23.

### D-016 A8: the 5-second pre-shock pause limit is approved
- **Date / by / status:** 2026-10-10 · supervisor (Dr. Senani Samarasinghe) · approved
- **Decision:** The time from "Stop CPR" to "Start CPR" must be at most 5 seconds. The value
  was provided by Arnikan on 2026-10-10 from team discussion; the approval date is still to be
  confirmed (`date_pending: true`, see D-033).
- **Affects:** A8; Increment 23. **Resolved:** OQ-014, OQ-033.

### D-027 A7 checks command order only; A4 owns stop-before-continue
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** A7 checks the order of commands only. When a command is missing, A7 reports
  "not evaluable because of Ax". A "stop" given before "continue" is A4's mistake; A2 does not
  also fail for it.
- **Reason:** A mistake in one step is never evidence of a mistake in another (D-119): A2's own evidence shows no mistake.
- **Affects:** A2, A4, A7; Increments 19 and 22. **Resolved:** OQ-011.

### D-013 R8: one-visible-zone inference, owned by the rule engine
- **Date / by / status:** 2026-10-10 · Arnikan · approved; **the inference part is superseded by
  D-116** (2026-10-19): with one zone in view R8 gives Unable to Verify
- **Decision:**
  - **Both placement zones visible:** compare the apical and sternal placement times directly.
  - **Only one zone visible:** compare that zone's placement time with the first placement time.
    The same time (within a window) means that paddle was first; clearly later means the other
    paddle was first. The result is recorded as inferred.
  - **Not determinable:** Unable to Verify.
  - **Who infers:** the rule engine; upstream only reports what is visible.
- **Reason:** In some camera angles only one zone is annotated, and the zones are far apart.
  The idea came from Arnikan.
- **Alternatives considered:** No inferred result for R8 (the original brief), and inference
  in video postprocessing.
- **Affects:** R8; P-015; Increments 4, 5, 10, 12. **Related:** D-014, D-015, OQ-004, OQ-006.

### D-058 R8 with a missing placement event: Unable to Verify, no inference
- **Date / by / status:** 2026-10-13 · agent proposal approved by Arnikan · approved
- **Decision:** In both of these cases R8 gives **Unable to Verify**, flagged
  `placement_missing`, with no inference and never `wrong_order`. R3 reports the missing
  placement.
  - **(a)** the visible zone's paddle has no placement event;
  - **(b)** both zones are visible but one paddle's placement event is missing.
- **Reason:** A missing event does not show the order, and the missing placement is R3's
  finding (D-003). "The visible paddle was never placed, so the other was first" is not shown
  by the evidence, because it may have been placed outside its zone.
- **Affects:** R8, R3; P-015; Increment 12. **Resolved:** OQ-040.

### D-060 An assumed result prevents an overall Pass
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** When R8 uses the apical-first fallback (D-014), its result is **assumed**, not
  evaluated. Like a pending rule (D-055), it makes the overall result **incomplete** ("assumed
  result, to be checked by the evaluator"), never Pass. A Fail in an evaluated rule still makes
  the overall result Fail.
- **Reason:** Consistency with D-055: a Pass must mean every step was actually checked.
- **Affects:** R8; P-015, P-017; Increments 8 and 12.

### D-014 "First paddle taken is apical" is an off-by-default fallback
- **Date / by / status:** 2026-10-10 · Arnikan · approved; **applied by time since D-118**
  (2026-10-19): the takes say which paddle is which (A-027), so the fallback assumes only that the
  paddle taken first was also placed first, and applies only when that is the apical one
- **Decision:** The team's assumption that the first paddle taken is the apical one may be used
  only as a configurable last resort, **off by default**. If it is used, R8's result is
  "assumed apical first, to be checked by the evaluator", and it prevents an overall Pass
  (D-060).
- **Affects:** R8; P-015; setting `assume_first_taken_is_apical`. **Open question:** OQ-006.

### D-015 Whether an inferred Fail counts as Fail is undecided
- **Date / by / status:** 2026-10-10 · Arnikan · undecided; **no longer applicable** (D-116,
  2026-10-19): R8 has no inferred result, and the setting is removed
- **Decision:** One setting, `inferred_fail_outcome`. Until it is decided, an inferred Fail is
  reported as Unable to Verify, flagged `inferred_fail_policy_undecided`.
- **Affects:** R8; P-015. **Open question:** OQ-005.

### D-017 Command names follow the proposal (A1–A6) and are provisional
- **Date / by / status:** 2026-10-10 · Arnikan · interim
- **Decision:** There are six action-specific command names: oxygen away, continue
  compressions, stand clear, stop compressions, shock, start compressions. All names and phrases
  are provisional until the medical-faculty supervisor confirms them.
- **Alternatives considered:** One combined "compressions command" (AI proposal), rejected
  because it does not say which action was meant.
- **Affects:** A1–A8, R7; P-003, P-011. **Open question:** OQ-010. **Resolved:** OQ-032.

### D-047 The real CVAT tag for "first paddle placed"
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** CVAT `first_paddle_firmly_on_the_chest` means `first_paddle_placed`. There are
  no separate apical or sternal placement tags, so those names stay placeholders.
- **Affects:** R2, R8; P-003. **Resolved:** OQ-003. **Open questions:** OQ-004, OQ-008.

---

## Evidence and coverage

### D-007 Coverage policy for a missing event: covered → Fail, not covered → Unable to Verify
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** If a required event is missing and the area or audio was clearly observable, the
  result is Fail. If it was not observable, the result is Unable to Verify. Rules never decide
  this themselves; one configurable policy does.
- **Affects:** all rules; P-008; Increment 4.

### D-008 Coverage "unknown" is undecided (interim: Unable to Verify)
- **Date / by / status:** 2026-10-10 · Arnikan · undecided
- **Decision:** When nobody knows whether the event was observable, the interim result is
  Unable to Verify, flagged `coverage_policy_undecided`. Changing the config is the only change
  needed once this is decided.
- **Affects:** all rules; P-008. **Open question:** OQ-001.

### D-009 Coverage by region, source and modality, from a timeline header
- **Date / by / status:** 2026-10-13 · Arnikan (agent proposal approved) · approved
- **Decision:**
  - **Where coverage comes from:** a header sent with each timeline (which analyses ran, and
    explicit coverage per camera region, source or modality). The most specific information
    wins.
  - **No header:** coverage is unknown.
  - **Outcome overrides:** each outcome can be overridden per region, source or modality.
- **Reason:** Without it, "no audio events" cannot be told apart from "audio not analysed".
- **Affects:** all rules; P-006, P-007, P-008; Increment 4. **Open question:** OQ-020.

### D-010 Low confidence is never absence
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** If an event is missing but a low-confidence detection of it exists, the result
  is Unable to Verify (`low_confidence_evidence`), **never Fail**. This is not configurable, and
  it includes low-confidence ambiguous commands that could have been the event.
- **Affects:** all rules; P-008, P-012, P-013; Increments 4, 5, 6.

### D-011 Event time is the start time
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** All order and timing comparisons use when an event **starts**. (The check that
  events fit inside the recording uses the end time; see D-034.)
- **Affects:** all timing rules; P-002 to P-012.

### D-012 Repeated events are kept
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Every occurrence of an event is kept in time order; none is merged or dropped.
  Each rule decides which occurrence counts.
- **Affects:** all rules; P-003, P-012. **Open questions:** OQ-021, OQ-022, OQ-023.

### D-021 Duplicate merging and confidence thresholds belong upstream
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Video postprocessing and audio command detection merge duplicate detections and
  choose their own thresholds. The rule engine keeps its own threshold check as a configurable
  safety net (a threshold of 0 disables it).
- **Affects:** P-004, P-005. **Open question:** OQ-019.

### D-029 Unknown labels raise a warning
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Any label not in the vocabulary raises the `unknown_labels_present` anomaly, so
  the report shows a possible naming mismatch instead of silently treating the event as
  missing.
- **Affects:** P-003, P-005.

### D-030 Duplicate shocks are not merged
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Two shock indications are not merged. The `multiple_shocks` anomaly records
  whether they fall within the simultaneous window ("possibly the same shock detected twice").
- **Affects:** R5 and every shock-dependent rule; P-005, P-009. **Resolved:** OQ-024.

### D-031 Human and model evidence for one event is flagged, not rejected
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** `mixed_evidence_sources` stays a flag.
- **Affects:** P-005. **Resolved:** OQ-025.

### D-032 One camera angle and one recording per timeline
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** A timeline mixing camera angles or recordings is rejected. Events with no camera
  angle (such as audio) do not count as a second angle.
- **Affects:** P-002. **Resolved:** OQ-026. **Open question:** OQ-038.

### D-034 Duration tolerance for the timeline header
- **Date / by / status:** 2026-10-13 · Arnikan · interim (placeholder value)
- **Decision:** An event may end up to `duration_tolerance_seconds` (placeholder 0.5 s) after
  the recording's stated duration. Beyond that, the header is rejected.
- **Affects:** P-006. **Open question:** OQ-018.

### D-035 Annotation timelines: video assumed covered, flagged
- **Date / by / status:** 2026-10-13 · Arnikan · interim (development assumption A-001)
- **Decision:** The annotation adapter declares `analyses_run: {video: true, audio: false}`.
  Every result built on an annotation timeline carries `annotation_coverage_assumed`, so it is
  never mistaken for a real assessment.
- **Affects:** P-001; Increment 10. **Resolved:** OQ-028.

### D-036 No time windows for coverage yet
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** Coverage applies to the whole recording. The engine already accepts an optional
  time window per question, so windows can be added later without changing any rule.
- **Affects:** P-007, P-008. **Resolved:** OQ-027.

### D-092 Partial zone visibility: coverage within a time window
- **Date / by / status:** 2026-10-17 · Arnikan · approved. **Replaces D-036** for placement zones
  that have visibility intervals; everything else stays per recording.
- **Decision:** The exporter's zone intervals are used in coverage, through the existing `window`
  parameter.
  - **For a time window:**
    - covered only if the zone is visible **throughout** the window;
    - **unknown** if it is visible for only part of it;
    - **not covered** if it is never visible in it.
  - **Without a window,** a zone visible for only part of the recording is **unknown**, not
    covered.
  - **Where the intervals come from:** the annotation adapter puts them in the timeline header
    (`visibility`: region → intervals in seconds). No rule changes.
- **Reason:** a zone out of view at the moment a placement was expected can't show whether the
  placement happened. A missing placement then is Unable to Verify, never a Fail.
- **Affects:** P-007, P-030; R3, R8.

### D-094 Screen coverage for R5
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:**
  - **Derived like the zones:** the `defibrillator_screen` track's visibility is derived by the
    exporter (`screen_tracks`, `screen_visibility`) and the adapter exactly as for the placement
    zones: intervals in the header; no track → unknown; never visible → not covered.
  - **Its region:** `engine.yaml` has a region `screen` governing `shock_delivered_on_screen`.
  - **R5:** a missing shock on screen while the screen is out of view gives **Unable to Verify,
    never Fail**. Out of view means not covered, so the result is Unable to Verify. A screen
    with no track is unknown, which is Unable to Verify under the interim policy (OQ-001).
  - **An older export without the screen fields** gives unknown.
- **Affects:** P-030, P-007; R5 (Increment 13).

### D-100 R5's preceding steps are a setting; unset means order not checked
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Superseded in part (2026-11-24, Increment 26):** R5's `preceding_steps` is retired (D-123); R5
  judges only the shock indication. `order_not_checked` stays for other rules (R4).
- **Decision:**
  - **The setting:** the list of steps that must come before the shock is a config setting,
    `configs/rules.yaml` R5 `parameters.preceding_steps` (canonical events). It is **unset**
    (null) until the supervisor answers OQ-013.
  - **While unset:** R5 checks presence only (one shock on the screen) and flags
    `order_not_checked`. Like `timing_not_checked` (D-062), this stops the overall result from
    being Pass ("order not checked" in the Incomplete list).
  - **Once set:**
    - an observed step that starts after the shock → **Fail `wrong_order`**;
    - a step not observed → its order is not checked (`order_not_checked`), and R5 doesn't fail
      for it, because the missing step is that step's own rule's finding;
    - otherwise → Pass – Direct.
  - **A setting that isn't a list of canonical events** is a configuration error, recorded as
    `engine_error` (D-063).
- **Affects:** R5 (P-033), P-017. **Open question:** OQ-013.

### D-101 R5's missing shock: the screen must be visible over the shock window
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** For a missing shock on the screen, R5 fails (`missing`) only if the screen was
  visible **throughout the window from `paddles_firmly_on_chest` to
  `paddles_removed_after_shock`**. Otherwise it gives Unable to Verify (D-094).
  - If either tag is missing (or the removal comes first), the whole recording is used.
  - **One shock:** two or more shock indications remain the preparation anomaly
    `multiple_shocks` (D-039), and R5 then gives Unable to Verify.
  - Low confidence is never a Fail (D-010).
- **Reason:** the shock is expected while the paddles are on the chest. The screen being out of
  view then means the shock could not be seen, not that it didn't happen.
- **Affects:** R5 (P-033).

### D-095 R2 when the first placement is missing: zone coverage over the window
- **Date / by / status:** 2026-10-17 · Arnikan · approved; **its failure code is replaced by
  D-097** (`first_placement_not_observed`)
- **Decision:** When the first placement isn't seen, R2 asks coverage for both placement zones
  over the window from `first_paddle_taken` to `second_paddle_taken` (D-092).
  - Both zones visible throughout the window → **Fail** (first "first missing", now
    `first_placement_not_observed`, D-097).
  - Otherwise → **Unable to Verify**.
  - Once the gate is approved, derived placements flagged `possible_parallel_placement` give
    **Fail `simultaneous`** (D-091).
- **Affects:** R2 (P-032). **Resolved:** OQ-058 (by D-097).

### D-096 Each camera angle is a separate video; results are never compared across angles
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** In this project each camera angle (LL, LS, T) is treated as a separate video,
  even though the same procedure is recorded from three angles. Results are never compared or
  cross-checked across angles, and no cross-view comparison is built. Each recording is
  assessed on its own evidence (D-032: one camera angle per timeline).
- **Note:** the R2 dry run of 2026-10-17 listed results per participant across views. That
  listing is not used for anything. The camera-angle evidence report compares what each view
  **can** show, to choose a camera angle (OQ-038); it doesn't cross-check results.
- **Affects:** every rule; the engine, the adapter and the exporter work per recording.

### D-097 R2: a first placement not observed is its own failure code
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** When the first placement is missing while both placement zones were visible
  throughout the window (first paddle taken → second paddle taken), R2 fails with a new code,
  **`first_placement_not_observed`**. It means **"either the paddles were placed in parallel, or
  the second paddle was taken before the first was placed"**, following the annotators'
  convention (A-019).
  - The code "first missing" is not used for this case. R2 no longer produces it, and it is
    removed from the output contract.
  - Once the gate is approved, derived parallel placements refine the result to
    **`simultaneous`** (D-091).
- **Reason:** without the first-placement tag, the evidence can't tell a parallel placement from
  taking the second paddle first. The code names exactly what was observed, not a guess.
- **Affects:** R2 (P-032); the output contract (v4). **Resolves:** OQ-058.

### D-098 A parallel placement fails both R2 and R8, with a shared cause flag
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** R2 and R8 are separate checklist criteria, so a parallel placement fails
  **both**, each with **`simultaneous`**, even though one action causes both.
  - **Not a dependency cascade:** R8 has no dependency on R2. R8 can be evaluated, and the
    apical paddle was not placed first. Since D-119 this follows directly from the policy (each
    rule fails on its own evidence); it is no longer an exception.
  - **The shared cause flag:** both results carry `possible_parallel_placement`, so the feedback
    module can explain that one action caused both failures. Results resting on derived
    placements also carry `derived_placement`.
  - **The overall result** lists two mistakes, R2 and R8.
  - **The gate still applies:** as with every derived placement, only once it is approved for
    that export and its settings (D-088, D-091).
- **Open question:** whether a parallel placement should count as two mistakes or one is OQ-059
  (supervisor).
- **Affects:** R2 (P-032), R8 (P-015); the output contract (v5).

### D-099 R8 judges zone visibility over the placement phase
- **Date / by / status:** 2026-10-17 · agent proposal approved by Arnikan as interim · interim.
  The validation report of the final export will show whether it discards real placements (as
  P06_T might, with its apical zone only partly in view), and it will be refined then.
- **Decision:** R8's one-zone inference uses the zone windows (D-092).
  - **When a zone counts as visible:** when it is covered over the **placement phase**. That runs
    from the first paddle taken to paddles firmly on chest. When either tag is missing, it starts
    at the earliest placement and ends at the second paddle taken, or else at the latest
    placement. Without any of these, the whole recording is used.
  - **A zone visible for only part of the phase,** or with no track, does not count as visible.
    LL views, with no sternal zone track, therefore use the one-zone inference with the apical
    zone.
  - **A paddle whose zone was visible but whose placement is missing** gives Unable to Verify,
    `placement_missing` (D-058).
  - **When both placements are observed,** they are compared directly, whatever the zones
    show.
- **Reason:** the question is whether the zone was in view while the paddles were being placed,
  not at some other time in the recording.
- **Affects:** R8 (P-015).

### D-104 R6: a removal is judged against the shock on the screen
- **Date / by / status:** 2026-10-17 · Arnikan · approved (R6 itself stays pending until the
  supervisor confirms its definition)
- **Decision:** `paddles_removed_after_shock` means only that the paddles were removed. **It
  doesn't prove a shock** (paddles are sometimes removed without one).
  - **No shock time** (no shock on the screen, or several, D-093, D-039) → **Not evaluable
    because of R5**, even if a removal is tagged.
  - **A shock time taken from the removal itself** (only with `shock_time_fallback: removal`)
    → Unable to Verify: a removal can't be judged against its own time. *Withdrawn by D-115: the
    shock time is never taken from the removal, so this case can't arise.*
  - **With a shock time:**
    - a removal after the shock → Pass;
    - a removal before the shock but within `simultaneous_window_seconds` → treated as at the
      shock (annotation timing), so Pass;
    - a removal clearly before the shock → **Fail `removed_before_shock`**;
    - **past the gate,** a derived placement episode that ended by a real exit (`ended_by_exit`)
      clearly before the shock, with no placement of that paddle on at the shock, is also
      evidence of **`removed_before_shock`** (flagged `derived_placement`). Each derived
      placement now records `end_frame`, `end_seconds` and `ended_by_exit`.
  - **Time limit:** `shock_to_removal_seconds` stays unset, so a Pass is flagged
    `timing_not_checked`. An approved "no limit" (D-103) passes fully; an approved value that is
    exceeded is **Fail `too_late`**.
  - **No removal** → **Fail `missing`** only if both placement zones were visible throughout from
    the shock time to the end of the recording (D-092, A-022). Otherwise Unable to Verify. Low
    confidence is never a Fail (D-010).
- **Reason:** the proposal's failure is "a paddle is visibly removed before shock". Only the
  screen gives the shock time, and the zones are the best available coverage for a removal.
- **Affects:** R6 (P-034); P-031 (episode end metadata). **Assumption:** A-022.

### D-105 R6 tolerates a removal shortly before the shock appears on the screen
- **Date / by / status:** 2026-10-17 · Arnikan · approved (the value is a placeholder)
- **Decision:** the defibrillator screen may show the shock slightly **after** the discharge, so a
  correct learner can remove the paddles before the screen updates. R6 uses its own setting,
  **`removal_before_screen_tolerance_seconds`** in `engine.yaml` (placeholder), instead of
  `simultaneous_window_seconds`.
  - A removal tag, or the end of a derived placement, up to this long before the shock on the
    screen counts as at the shock (Pass). More than this before it is `removed_before_shock`.
  - **Placeholder value: 0.5 s**, the same as the simultaneous window it replaces, so results
    don't change until a value is chosen.
- **Evidence (interim export of 2026-10-16, LS and T videos with both tags, n = 20):** the
  removal tag came **after** the shock on the screen in all 20, by 0.13 to 1.40 s (median
  0.88 s). No removal came before the screen, so this data doesn't show the screen delay, and
  can't bound the tolerance. The distribution is in progress.md (Increment 15).
- **Reason:** a screen delay is a property of the device, not annotation timing, so it is tuned
  separately from the general simultaneous window.
- **Affects:** R6 (P-034). **Open question:** OQ-018 (engineering placeholder values).

### D-106 R3: placement timing and presence; a missing tag needs both zones in view
- **Date / by / status:** 2026-10-17 · Arnikan · approved (R3 itself stays pending until the
  supervisor confirms its definition)
- **Decision:**
  - **Direct evidence** (needs a shock time, which comes only from the screen, D-093):
    - a `paddles_firmly_on_chest` tag at or before the shock → Pass – Direct. A tag within
      `simultaneous_window_seconds` after it counts as at it (annotation timing);
    - past the gate, **both** derived placements at or before the shock → Pass – Direct, flagged
      `derived_placement`;
    - only tags clearly after the shock → **Fail `placed_after_shock`**. Direct evidence of the
      mistake comes before the inference.
  - **Missing direct evidence:** first the inference from `inference_sources` (D-057, D-102) →
    Pass – Inferred. Then, without a shock time → Not evaluable because of R5. Then coverage.
  - **Coverage:** `paddles_firmly_on_chest` isn't tagged when only one paddle is visible
    (A-019). A missing tag is **Fail `missing`** only if both placement zones were visible
    throughout the placement phase, from first paddle taken to the shock (from the start of the
    recording when first paddle taken is missing). Otherwise Unable to Verify. Low confidence is
    never a Fail (D-010).
  - **`not_in_zone` is not produced** until the supervisor approves the chest regions (OQ-012).
    Until then R3 checks placement timing and presence only.
  - **A new code for R3:** `missing`. The brief's R3 codes (`not_in_zone`, `placed_after_shock`)
    have none for a placement that never happened.
- **Consequence:** with the proposal's sources, a shock time always means a shock on the screen,
  which is itself an inference source. The coverage step (and so `missing`) is therefore reached
  only if `inference_sources` drops the shock on screen.
- **Affects:** R3 (P-035, P-016). **Open questions:** OQ-012, OQ-060, OQ-061.

### D-107 R3/R4 inference: either source is enough, removal even without a shock time
- **Date / by / status:** 2026-10-17 · Arnikan · approved (follows the proposal; the supervisor is
  asked in OQ-060 and OQ-061); **withdrawn by D-115** (2026-10-19) as far as the removal goes: R3/R4
  infer only from the shock on the screen
- **Decision:** R3 and R4 can each be **Pass – Inferred** when either `shock_delivered_on_screen`
  or `paddles_removed_after_shock` is confidently confirmed. **One is enough.**
  - `inference_sources` lists both for R3 and R4, in that order. The first listed source that is
    confirmed is cited, so the shock on the screen is cited whenever it is there.
  - **A removal alone gives Pass – Inferred even without a shock time** (views without the screen),
    because the inference doesn't need a time.
  - **The contradiction is linked on those results:** an inference from the removal is flagged
    **`inferred_from_removal`**, and its reason names A-021 and D-102 (paddles are sometimes
    removed without a successful shock).
- **Consequence (as D-106 for R3):** with both sources listed, R3's `missing` and R4's
  `not_pressed` can't be reached. With a shock time there is a shock on the screen, which infers.
  Without one, a removal infers, and otherwise the rule is Not evaluable because of R5.
- **Affects:** R3 (P-035), R4 (P-036); P-016. **Assumption:** A-021. **Open questions:** OQ-060,
  OQ-061.

### D-108 R4: both buttons pressed after the placement, at or before the shock
- **Date / by / status:** 2026-10-17 · Arnikan · approved (R4 itself stays pending until the
  supervisor confirms its definition)
- **Decision:**
  - **The placement** is `paddles_firmly_on_chest`, or, past the gate, the later of the two
    derived placements (both paddles on).
  - **Direct evidence:** `both_paddle_buttons_pressed` after the placement and at or before the
    shock → Pass – Direct. The same annotation-lag tolerance as R3 applies
    (`simultaneous_window_seconds`, around the placement and after the shock).
    - A press clearly before the placement, and none valid → **Fail `before_placement`**. Without
      a shock time, only when no press came after the placement, since that one may have been
      valid.
    - No placement observed → Pass – Direct, flagged `order_not_checked` (R3 reports the missing
      placement). The overall result can't be Pass then (D-100).
    - Presses only clearly after the shock → Unable to Verify, `contradictory`: the screen showed
      the shock before any press (an agent proposal, approved with this increment).
  - **Missing direct evidence:** first the inference from either source in `inference_sources`
    (D-107). Then, without a shock time, Not evaluable because of R5. Then coverage.
  - **Paddle visibility:** the exporter derives `paddle_apical` and `paddle_sternal` visibility
    intervals exactly as for the zones and the screen (`paddle_tracks`, `paddle_visibility`;
    exporter version 2). The adapter maps them to the visibility-only regions `apical_paddle` and
    `sternal_paddle` (a region with no event, asked by name). **`not_pressed`** is a Fail only if
    both paddles were visible throughout from the placement to the shock (from the recording's
    start when no placement is known). Otherwise Unable to Verify. Low confidence is never a Fail.
  - **Repeated presses** stay the supervisor's question (OQ-023). The count stays undecided, and
    any valid press satisfies the rule (D-012).
- **Unreachable for now:** like R3's `missing`, `not_pressed` can't be reached while either
  source is in `inference_sources` (D-107).
- **Affects:** R4 (P-036); P-030, P-007 (paddle regions). **Open questions:** OQ-023, OQ-061.

### D-111 Step 9d: per-zone gel applications derived from the hand and zone boxes
- **Date / by / status:** 2026-10-17 · Arnikan · approved (the values are placeholders, to be
  tuned from `gel_validation.md`)
- **Decision:** the rule engine's exporter (not Ananth's files; CVAT stays frozen) derives a gel
  application per zone, as 9c does for placements (`annotation/derive_gel_applications.py`).
  - **Gel phase:** from the start of the recording to the first placement
    (`first_paddle_firmly_on_the_chest`, else the earliest 9c placement of the same export), else
    to `first_paddle_taken`. The exporter can't check the 9c gate (the export ID is the hash of its
    own output), so 9d's settings hash includes 9c's, and the 9d review covers it.
  - **Application:** the `learner_hand` box stays within `gel_hand_zone_max_gap` of a zone box for
    at least `gel_dwell_frames` frames. The gap is the distance between the two boxes relative to
    the frame diagonal (proximity, not overlap, A-025), and the hand needn't be still. A frame goes
    to the nearest zone only if the other visible zone is at least `gel_zone_nearer_ratio` times
    further; otherwise it is ambiguous.
  - **Visits:** separate visits to a zone count separately. A dip out of range of up to
    `gel_exit_frames` frames stays within one visit.
  - **Could it have been missed?** The bottle period runs from the hand box's first to its last
    frame in the gel phase; a frame inside it without a hand box is hidden. Per zone:
    - an application → **gelled**;
    - zone visible on every frame of the bottle period, hand never hidden, no application → **not
      gelled**;
    - otherwise → **unknown**;
    - no hand box in the gel phase → every zone **unknown**, plus the review issue
      `gel_hand_not_tracked` (export issues and the audit).
  - **Cross-check:** each application should have a `Gel applied` tag within
    `gel_tag_agreement_frames` of its visit. `gel_validation.csv`/`.md` give, per video and zone:
    the applications, the smallest gap, the dwell, hidden and ambiguous frames, the tag agreement
    and every disagreement. The summary gives the distribution of gaps for tuning. Disagreements
    never drop an event.
  - **Events:** `apical_gel_applied` / `sternal_gel_applied` (new canonical events), direct
    evidence, flagged `derived_gel_application`, with the zone, method and settings hash in
    metadata. Each zone's status is in the record (`gel`). Exporter version 3.
- **Production:** video postprocessing should produce the same per-zone events from the
  `learner_hand` and zone detections ([upstream_requirements.md](upstream_requirements.md)).
- **Affects:** P-037; R1. **Assumptions:** A-023, A-024, A-025. **Open questions:** OQ-018,
  OQ-021.

### D-112 The 9d gate: R1 uses derived gel only for a reviewed export
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** as for 9c (D-088), a review record in `annotation_export.yaml`
  (`derived_gel.reviewed_for_r1`) names the export ID and the hash of the 9d settings. Only past it
  does the Increment 10 adapter pass on the derived gel events, and turn each zone's status into
  the coverage of the visibility-only regions `apical_gel` and `sternal_gel`: gelled or not gelled
  → covered (an application there would have been seen), unknown → unknown. Before it, R1 uses the
  tag-count proxy (D-113).
- **Affects:** P-001, P-030, P-037; R1.

### D-113 R1: per zone past the 9d gate, the tag-count proxy before it
- **Date / by / status:** 2026-10-17 · Arnikan · approved (R1 stays pending until the supervisor
  confirms its definition)
- **Decision:**
  - **First:** gel only after the first placement → `after_placement` (D-109).
  - **Past the 9d gate (each zone's gel status known):**
    - both zones gelled before the placement → Pass, flagged `derived_gel_application`;
    - one gelled, the other not gelled → `applied_once`;
    - neither gelled → `missing`;
    - otherwise (a zone unknown) → Unable to Verify.
  - **Before the gate (tag-count proxy):** zone visibility during the gel phase stands for "the
    gel could have been seen" (A-026). Tags closer than `gel_minimum_gap_seconds` (placeholder
    0.4 s, lowered from 1.0 s after the interim proxy check, OQ-018) count as one application.
    - **Both zones visible throughout:** 2 or more separate applications → Pass; 1 →
      `applied_once`; 0 → `missing`.
    - **One zone visible:** 0 → `missing`; 1 or more → Unable to Verify, since the tags may all be
      on one zone.
    - **No zone visible, or unknown:** Unable to Verify.
    - **Low confidence** is never a Fail (D-010).
  - **Time period:** the interval between the two applications is checked against
    `gel_application_period_seconds`. Unset → `timing_not_checked`; an approved value exceeded →
    `outside_time_period`; an approved "no limit" → checked (D-103).
  - **Not checked:** the order between the zones; more than two applications (OQ-021).
- **Affects:** R1 (P-038). **Assumption:** A-026. **Open questions:** OQ-016, OQ-021.

---

## Shock time and command timing

### D-023 Shock time falls back to paddle removal, flagged
- **Date / by / status:** 2026-10-13 · Arnikan · approved; **replaced by D-093** (2026-10-17) as
  the default; **withdrawn by D-115** (2026-10-19): the fallback and its setting are removed.
- **Decision:** If no shock is confirmed on screen, the shock time is taken from the first
  paddle removal. Every timing result that uses it is flagged `shock_time_from_removal`.
- **Reason:** Removal happens after the shock, so delays measured from it look shorter.
- **Affects:** R6, R7/A6, A1–A5, A8; P-009, P-011, P-012.

### D-093 The shock time comes only from the screen
- **Date / by / status:** 2026-10-17 · Arnikan · approved. **Replaces D-023** as the default.
- **Decision:**
  - **Only from the screen:** the shock time is established only from
    `shock_delivered_on_screen`, which is visible in LS-angle videos. The interim data shows it
    in some T videos too (see the camera-angle evidence document).
  - **Never inferred:** if no shock is seen on the screen, there is no shock time. It is never
    inferred from paddle removal or anything else.
  - **The setting:** `engine.yaml` `shock_time_fallback: none`. The removal fallback stays in
    the code behind `shock_time_fallback: removal`. D-023, D-024, D-053, D-054 and D-059 apply
    only with that setting.
  - **Without a shock time:**
    - every shock-dependent rule (R6, R7/A6, A1–A5, A7, A8, and R3's direct check) is
      **Not evaluable** because of R5;
    - "resume compressions" commands stay unresolved (`no_shock_time`).

    The context still lists start commands as ambiguous (no shock time), but under `none` no
    rule uses that, since every rule needing the restart is already Not evaluable.
  - **Unchanged:** R3/R4's inference from paddle removal (P-016). Removal still confirms that
    the paddles were placed; it just doesn't give a time.
  - **This supersedes the A6 clause of the supervisor's proposal** (Arnikan, 2026-10-17). It is
    to be mentioned to the supervisor (OQ-057).
- **Reason:** a time inferred from a later event is not an observed shock time. Rules that need
  it should not be judged on an estimate.
- **Affects:** P-009, P-011, P-012; R6, R7/A6, A1–A8. **Open question:** OQ-057.
- **Updated by D-115 (2026-10-19):** the removal fallback and its setting are removed from the
  code, and so is R3/R4's inference from the removal. The "A6 clause" attribution above was not
  verified against the proposal.

### D-115 A paddle removal is never evidence of a shock
- **Date / by / status:** 2026-10-19 · Arnikan · approved. **Withdraws D-023, D-024, D-053, D-059,
  D-102 and D-107.**
- **Decision:** a paddle removal (`paddles_removed_after_shock`) is never taken as evidence that a
  shock was delivered, or of when it was. Both places where the engine did so are removed:
  - **The shock time from the removal:** the `shock_time_fallback` setting and its code are
    removed. The shock time comes only from the shock seen on the screen. With none, there is no
    shock time, and every shock-dependent rule is Not evaluable because of R5. The flags
    `shock_time_from_removal` and `command_before_removal` are gone.
  - **R3/R4 inference from the removal:** `inference_sources` lists only the shock on the screen.
    The rules refuse the removal as a source (a configuration error, D-063), and the flag
    `inferred_from_removal` is gone. Without a shock on the screen, R3 and R4 are Not evaluable
    because of R5.
- **Where the idea came from:** Arnikan checked the original documents and found **no inference
  rule** stating that a paddle removal implies a shock. The two uses came from the rule engine
  brief: R7/A6's "Shock time (R5, or R6 as fallback)", and R3's "Pass – Inferred if
  `shock_delivered_on_screen` OR `paddles_removed_after_shock`". Earlier entries credited them to
  the proposal (D-093's "A6 clause", D-102's "follows the proposal"); those attributions were not
  verified against the proposal.
- **Reason:** paddles are sometimes removed without a successful shock (the observation behind
  A-021 and D-102), so a removal doesn't show that a shock happened, nor when.
- **Unchanged:** R6 still judges the removal against the shock on the screen (D-104, D-105). R5
  still uses the removal tag only as the end of the window in which the screen must have been
  visible (D-101); that is not an inference.
- **Affects:** P-009, P-011, P-012, P-014, P-016, P-021, P-034, P-035, P-036; R3, R4, R6, and
  R7/A6 and A8 when built; the output contract (v11). **Resolves:** OQ-060.

### D-116 R8 has no one-zone inference: one zone in view is Unable to Verify
- **Date / by / status:** 2026-10-19 · Arnikan · approved. **Supersedes the inference part of
  D-013**; D-015 no longer applies.
- **Decision:** when only one placement zone is in view (one placement seen, the other paddle's
  zone not covered over the placement phase), R8 gives **Unable to Verify**, flagged
  **`one_zone_in_view`**. There is no Pass – Inferred and no inferred mistake.
  - The both-zones direct comparison is unchanged, and so are `placement_missing` (D-058), the
    parallel placement (D-098) and the off-by-default apical-first fallback (D-014, D-060).
  - The settings that only the inference used are removed: `inferred_fail_outcome` (D-015) and
    `placement_match_window_seconds`. The flag `inferred_fail_policy_undecided` is gone, and R8
    no longer raises `contradictory` (R4 still does).
- **Reason:** under the team's labelling (A-027), `first_paddle_firmly_on_the_chest` (canonical
  `first_paddle_placed`) is the **apical** placement, not the earliest placement. Comparing the
  visible zone's placement with it is circular: with only the apical zone in view it always
  "matches" and gives a false Pass – Inferred, even when the sternal paddle went first.
- **Affects:** R8 (P-015); the output contract (v12). **Assumption:** A-027. **Closes:** OQ-005.

### D-039 Multiple shocks: no shock time is chosen
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** With more than one shock indication there is no shock time, not even from a
  removal. Shock-dependent facts are absent and flagged, never guessed.
- **Affects:** P-009 to P-012.

### D-040 Several candidates: use the earliest, record them all
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** When a key time has several candidate events (for example two "first paddle
  placed"), the earliest is used, and all candidates are recorded and flagged.
- **Affects:** P-009, P-012. **Open question:** OQ-022.

### D-041 Ambiguous commands near the shock, or with no shock time, stay unresolved
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** A "resume compressions" command within the simultaneous window of the shock
  (`command_near_shock`), or when there is no shock time (`no_shock_time`), is classified as
  neither continue nor start.
- **Affects:** A2, R7/A6, A7, A8; P-011.

### D-024 Under the removal fallback, commands before the removal stay unresolved
- **Date / by / status:** 2026-10-13 · Arnikan · approved; **withdrawn by D-115** (2026-10-19, no
  removal fallback)
- **Decision:** When the shock time comes from removal, every "resume compressions" command
  before the removal time is left unresolved and flagged `command_before_removal`.
- **Reason:** The real shock was earlier than the removal, so "before removal" does not prove
  "before the shock".
- **Alternatives considered:** Classify it as continue, with a flag (the Increment 5
  behaviour).
- **Affects:** A2, R7/A6, A7; P-011. **Resolved:** OQ-029.

### D-025 The restart is the earliest start command after the shock
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** For R7/A6 and A8, the "start compressions" anchor is the earliest start command
  after the shock. A start command at or before the shock does not count as the restart, and
  A7 reports it as a sequence problem (`start_command_before_shock`).
- **Affects:** R7/A6, A7, A8; P-012. **Resolved:** OQ-030. **Refined by:** D-053, D-054 and D-059, for the
  case where the shock time is not known exactly.

### D-053 A start command before the removal is timing-ambiguous, not a mistake
- **Date / by / status:** 2026-10-13 · Arnikan · approved; **withdrawn by D-115** (2026-10-19, no
  removal fallback)
- **Decision:** Under the removal fallback, an explicit "start compressions" said before the
  removal is treated like a "resume compressions" there (D-024). The real shock happened at an
  unknown time before the removal, so the command may be a genuine restart. Therefore:
  - It does **not** count as the restart, and it is **not** treated as a mistake. It is flagged
    `command_before_removal` and listed as ambiguous, not as a start before the shock.
  - Rules that need the restart (R7/A6, A8) give **Unable to Verify, not Fail**, whenever the
    restart is ambiguous, even if a later start command exists.
  - A7 must **not** report it as a sequence error.
  - Each start command is checked on its own, so a later start after the removal can still be
    the restart.
- **Reason:** D-004 (never blame the learner for missing data) and consistency with D-024.
- **See also:** D-054 (the same principle when there is no shock time at all), and OQ-041
  (planned R7/A6 and A8 behaviour under the fallback).
- **Alternatives considered:** Treat it as a start before the shock, which does not count and
  is reported by A7 (the agent's A-014 proposal), rejected.
- **Affects:** R7/A6, A7, A8; P-012, P-014. **Resolved:** OQ-039.

### D-059 R7/A6 and A8 under the removal fallback
- **Date / by / status:** 2026-10-13 · Arnikan · approved; **withdrawn by D-115** (2026-10-19, no
  removal fallback)
- **Decision:** When the shock time comes from paddle removal:
  - **Ambiguous restart:** an unresolved "resume compressions" before the removal (D-024) makes
    the restart ambiguous, exactly like an explicit start command before the removal (D-053).
    R7/A6 and A8 then give Unable to Verify.
  - **With no ambiguous command:** a start command after the removal is definitely the restart.
    It carries no fallback flag of its own.
  - **A8:** stop → restart does not depend on the shock time, so it is measured normally,
    without the fallback flag.
  - **R7/A6:** the delay measured from the removal is shorter than the real delay. If it
    already exceeds the limit, the result is a confident **Fail `too_late`**. If it is within
    the limit, the result is **Unable to Verify**, flagged `shock_time_from_removal`.
- **Reason:** The removal time is a lower bound for the delay since the real shock. A delay
  over the limit is therefore certain, and one within it is not.
- **Affects:** R7/A6, A8; P-012, P-014; Increments 21 and 23. **Resolved:** OQ-041.

### D-054 With no shock time, start commands are timing-ambiguous
- **Date / by / status:** 2026-10-13 · agent proposal approved by Arnikan · approved
- **Decision:** When there is no shock time at all (no shock and no removal, or multiple
  shocks), every "start compressions" command is listed as ambiguous: not counted as the
  restart, and **not** a mistake. A7 must not report it as a sequence error. Rules that need
  the restart are "not evaluable because of R5".
- **Reason:** The command's position relative to the shock is unknown, as in D-053. It was
  first included in D-053 and recorded separately on Arnikan's request.
- **Alternatives considered:** Listing them as ineligible, so A7 would report them (the
  Increment 5 behaviour), rejected.
- **Affects:** R7/A6, A7, A8; P-012.

---

## Engine design and configuration

### D-005 Rules in Python; clinical values in config, with provenance
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:**
  - Rules are written by developers in Python.
  - Clinical values (time limits) live in `configs/rules.yaml` with who provided and approved
    them, and when.
  - Unapproved values stay empty (null). A rule with an empty limit checks presence and order
    only, and says "timing not checked".
- **Affects:** all rules; Increment 2. **Open question:** OQ-016.

### D-006 Display order is separate from evaluation order
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** The order of rules in `rules.yaml` is the report and checklist order only. The
  engine works out the evaluation order from which rules need other rules' results; only
  circular dependencies are rejected.
- **Alternatives considered:** Evaluation order fixed in config (rejected: it would have
  refused valid configs).
- **Affects:** all rules; Increments 2 and 7.

### D-020 Canonical event names are emitted upstream
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Video postprocessing and audio command detection emit the agreed names directly.
  `vocabulary.yaml` is a thin safety layer and the team's reference list of agreed names.
- **Affects:** P-003; [upstream_requirements.md](upstream_requirements.md).

### D-028 The rule engine does not change `configs/pipeline.yaml`
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Audio command gaps are raised with Sanjeevan, not changed by the rule engine.
- **Affects:** OQ-009.

### D-061 A time limit with a value but no approver is ignored
- **Date / by / status:** 2026-10-14 · agent proposal approved by Arnikan · approved
- **Decision:** A clinical limit that has a value but no `approved_by` is not used. Timing is not
  checked, and the result is flagged `timing_not_checked` and `limit_not_approved`.
- **Reason:** D-005; clinical values are never invented or used before approval.
- **Affects:** every timed rule; P-024. **Resolved:** OQ-042. **See also:** D-062 (unchecked
  timing prevents an overall Pass).

### D-033 Approval date: structured `date_pending` flag
- **Date / by / status:** 2026-10-13 · Arnikan · approved
- **Decision:** An approved value may have no approval date only when its record says
  `date_pending: true`. Notes are human explanations only, and the system never reads them.
- **Alternatives considered:** Approver and date always together (Increment 2); approver
  without date allowed (`ddfa846`); a note-text check (Increment 4 draft). All replaced.
- **Affects:** Increment 4; D-016.

### D-037 Keep the new limit names and the unused limits
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** The new limit names are kept. `charge_to_shock_seconds` and every other unused
  limit stay empty, each with a note that no rule uses it yet.
- **Resolved:** OQ-034, OQ-035.

### D-038 No shared schema changes
- **Date / by / status:** 2026-10-10 · agent proposal approved by Arnikan · approved
- **Decision:** The shared event and rule-result formats are not changed. Extra detail (failure
  codes, flags, coverage) stays inside the rule engine.
- **Reason:** Ananth and Sanjeevan depend on the shared formats.

### D-045 Existing result statuses only
- **Date / by / status:** 2026-10-10 · agent proposal approved by Arnikan · approved
- **Decision:** Pass – Direct, Pass – Inferred and Fail use their existing statuses. Unable to
  Verify, "not evaluable" and "pending" all use `unable_to_assess`, told apart by their reason
  and flags.
- **Affects:** all rules; P-014.

### D-049 Missing settings are errors, not silent defaults
- **Date / by / status:** 2026-10-10 · agent proposal approved by Arnikan · approved
- **Decision:** Every engine setting must be present in config, and a missing or mistyped
  setting stops the run with a clear message.
- **Reason:** A silent default would change results without anyone noticing.

### D-050 Rejections and anomalies have stable codes
- **Date / by / status:** 2026-10-10 · agent proposal approved by Arnikan · approved
- **Decision:** Every rejection, anomaly and flag has a stable code, listed in
  [anomalies.md](anomalies.md) and in [decision_flow.yaml](decision_flow.yaml), and checked by
  a test.

### D-070 The JSON report is a versioned contract with the feedback module
- **Date / by / status:** 2026-10-14 · Arnikan; the version triggers are set by Arnikan · interim
  until Sanjeevan confirms (OQ-045)
- **Decision:** The report from `rules/render.py` carries `report_version` (now 1).
  [output_contract.md](output_contract.md) documents its structure and every result, flag and
  code that the feedback module may receive, with each code's status (built, planned, interim,
  undecided).
- **Version triggers:**
  - The version goes up whenever a report field or a code (overall result, rule kind, flag,
    anomaly, failure code or rejection) is **added, removed or renamed**, or its **meaning
    changes**.
  - A code already listed as planned **becoming built does not** change the version; only its
    status in the contract changes.
  - Every version change updates the contract and adds a changelog line.
- **Reason:** Sanjeevan builds the feedback module against this output. A versioned contract
  makes every change visible to him instead of silently breaking his code.
- **How it is kept true:** a test checks that the contract's version equals `report_version`,
  that its top-level keys and example match a real report, that its result tables match the
  code, and that it lists every code in [decision_flow.yaml](decision_flow.yaml) and every code
  the engine raises.
- **Affects:** P-027; Increment 9 onward. **Open question:** OQ-045.

### D-073 CVAT is frozen: names are mapped, never changed
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:** The CVAT project is frozen. Annotation is almost done and model training is about
  to start. The existing CVAT tags and component (track) names are used throughout the project
  and will not change.
  - Renaming or adding a CVAT label is never proposed. Any difference between a CVAT name and
    a canonical event name is handled by a mapping in `configs/rule_engine/vocabulary.yaml`.
  - The annotation entries `apical_paddle_placed` and `sternal_paddle_placed` in the vocabulary
    will therefore never be CVAT tags. They are planned as events derived by the rule engine's
    own exporter (Step 9c).
- **Reason:** Changing a label would invalidate annotations and training data that the whole
  team relies on.
- **Affects:** P-003; the vocabulary; Steps 9b and 9c.

### D-074 Annotation data for the rule engine comes from a separate exporter
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:**
  - **Ananth's dataset files are not modified:** `build_yolo_video_dataset.py`,
    `create_grouped_video_split.py`, `validate_yolo_dataset.py`, `events.jsonl`,
    `sample_manifest.csv`, the split files, and the existing audit script and its outputs.
  - **A separate exporter** reads the CVAT backups directly. It writes rule-engine annotation
    records to a separate output that the training pipeline never reads. The records contain:
    - every tag, including `first_paddle_firmly_on_the_chest`;
    - zone visibility from the zone tracks;
    - `stop_frame` and `duration_seconds`.
  - **The new annotation checks go in a separate audit script**, so the existing audit outputs
    don't change.
  - **Both run on the current backups now** and on the final backups once annotation is
    complete.
  - **A missing zone track means visibility unknown,** not "not visible".
  - **Off-pattern videos are listed for annotation review:** those whose zone tracks differ from
    their camera view's usual pattern, including the 6 with no zone track at all.
  - **The learner's procedure order is information only,** never an annotation issue.
  - **Thresholds (placeholders, accepted):** a zone moving more than 5% of the frame diagonal;
    repeated tags within 15 frames marked "possibly the same incident tagged twice".
- **Reason:** Training is about to start. The rule engine must not change any file that the
  training pipeline reads, or the image set it was built from.
- **Affects:** Steps 9b and 9c; Increment 10 (the adapter reads the exporter's output).
  **Resolves:** OQ-007, OQ-008.

### D-076 Video fps comes from the conversion report only
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:** The exporter takes each video's fps, width and height from
  `annotation/reports/phase4/video_conversion.csv` only, which it reads but never changes. There
  is no MP4 parser. A video missing from the report is an export issue (`fps_missing`), and no
  record is written for it. A frame count different from the report's is a warning.
- **Open question:** whether the converted videos have a constant frame rate is OQ-053 (Ananth).
- **Affects:** P-028. **Resolves:** OQ-047.

### D-077 The usual zone pattern per view is fixed in config
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:** `configs/rule_engine/annotation_export.yaml` `usual_zone_pattern` defines which
  zones each view normally shows:
  - LL: apical only;
  - LS: both;
  - T: both.

  The audit report prints the actual distribution per view beside it.
- **Affects:** P-029. **Resolves:** OQ-048.

### D-078 Output folders of the exporter and the audit
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - **Exporter:** writes to `data/rule_engine/annotation_export/<run>/`. It is not committed,
    and writing inside `data/video/` is refused.
  - **Audit:** writes to `annotation/reports/rule_engine_audit/<run>/`. These are small reports
    and can be committed, like the Phase 1 reports.
  - **Both** refuse a folder that is not empty.
- **Affects:** P-028, P-029. **Resolves:** OQ-049.

### D-079 The exporter reuses the training code by import, pinned by tests
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - **What is reused, by import only, from the existing scripts:** task discovery (from
    `audit_cvat_backups.py`) and box geometry (from `build_yolo_video_dataset.py`).
  - **So zone visibility always matches the training boxes:** a zone is visible on exactly the
    frames where the training dataset has a box for it (`track_box_at`, then `clip_box`).
  - **Tests pin the behaviour:**
    - the `track_box_at` behaviour itself;
    - the visible frames equal the frames on which `frame_boxes` returns the zone.
- **Affects:** P-028.
- **Resolves:** OQ-050.

### D-080 A zone track that is never visible means not covered
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:** A zone track that exists but is outside on every frame means the annotator saw no
  zone: coverage **not covered**. The audit lists it as information (`zone_track_never_visible`),
  not as an issue.
- **Affects:** P-029, P-030. **Resolves:** OQ-051.

### D-081 Derived per-paddle placements (Step 9c)
- **Date / by / status:** 2026-10-16 · Arnikan · approved (plan only; not built)
- **Decision:**
  - **Placeholders accepted:**
    - overlap ≥ 0.5 of the paddle box;
    - steady for 5 frames;
    - centre moving < 2% of the frame diagonal;
    - agreement with the tags within 15 frames.
  - **Evidence:** derived placements are **direct** evidence, flagged `derived_placement`, with
    the method in metadata.
  - **No event** when they disagree with the tags.
  - **Validation gate:** it needs `first_paddle_firmly_on_the_chest`, so it runs on the final
    backups. **R8 may not use derived placements until Arnikan has reviewed that report.**
- **Note (2026-10-16):** the smoke run found the tag already present in the corrected backups of
  one annotator. This doesn't change the gate.
- **Affects:** P-031; R8 (Increment 12). **Resolves:** OQ-052.

### D-082 The zone pattern is for the review list only; reviewed exceptions
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - **Where the usual pattern is used:** only by the annotation audit's review list. The rule
    engine never uses it, and it never affects a result.
  - **Reviewed exceptions:** `annotation_export.yaml` `reviewed_zone_exceptions` lists videos
    where an annotator confirmed that a zone was genuinely not visible. Each entry gives the
    task, the zone, `confirmed_by` and `confirmed_on`.
  - **Their effect:** those videos leave the review list (information
    `zone_exception_confirmed`), and Increment 10 treats the confirmed zone as **not covered**
    instead of unknown.
  - **A contradicted exception** (an exception for a zone that is visible) is put on the review
    list (`zone_exception_contradicted`).
- **Affects:** P-029, P-030.

### D-083 Ananth runs the exporter and the audit on the final backups
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:** The corrected CVAT backups are handed over to Ananth, and Arnikan no longer works
  with them. Ananth runs `export_rule_engine_records.py` and `audit_rule_engine_checks.py` on the
  final backup set, following [docs/annotation/rule_engine_export_howto.md](../annotation/rule_engine_export_howto.md).
  He sends Arnikan only:
  - `records.jsonl`;
  - `export_manifest.json`;
  - the audit outputs.

  He never sends any media. The scripts change nothing in his training data (D-074).
- **Open question:** when the final export will be available is OQ-054.
- **Affects:** P-028, P-029; Increment 10.

### D-084 Interim development data: the smoke-run export
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - Until the final export arrives, Increment 10 uses the smoke-run output of the 39 corrected
    backups as development data:
    - the records: `data/rule_engine/annotation_export/smoke-kartheepan/`;
    - the audit: `data/rule_engine/audit_smoke/kartheepan/`.
  - The data stays in the gitignored `data/rule_engine/` folder. **Exported records are never
    committed.**
  - P14_LS in this set is unreliable: `P14_LL.zip` contains a task named P14_LS, so the record may
    be either video.
- **Note:** this smoke run was made before D-085. Its manifest therefore hashed the whole ZIPs;
  nothing was opened or printed from the media. The exporter now hashes only the annotation JSON.
- **Affects:** Increment 10.

### D-085 Privacy: media in the CVAT backups is never read
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:** The CVAT backups may contain the video files.
  - Media content is never opened, listed in detail, or printed. Only the annotation JSON is
    read: `task.json` and `annotations.json`.
  - The exporter's manifest hashes only those two entries. A media entry's file name is used
    only to recognise the task.
  - A test checks that the export and the audit open no other ZIP entry.
  - Exported records and media are never committed.
- **Recorded in:** `agent_brief.md` (section 6, rule 8) and the agent's memory.
- **Affects:** P-028, P-029; Step 9c.

### D-086 Derived placements are checked against the tags, including parallel placement
- **Date / by / status:** 2026-10-16 · Arnikan · approved; **the T1 check is changed by D-118**
  (2026-10-19): T1 cross-checks only the apical placement, never the order
- **Decision:** The tags are T1 (`first_paddle_firmly_on_the_chest`) and T2
  (`paddles_firmly_on_chest`), following the annotators' convention (A-019). The window is 15
  frames.
  - **T1 present, both paddles derived:** the earlier placement must be within the window of
    T1. If not, there is no event for **either** paddle.
  - **T1 present, one paddle derived** (for example a one-zone view): the placement must not be
    earlier than T1 minus the window. The visible paddle may be the second one.
  - **T1 missing, both placements within `simultaneous_window_seconds` of each other:** both
    events are kept, flagged **`possible_parallel_placement`**. R2 and R8 can then fail with
    `simultaneous` on positive evidence (OQ-056). The window is read from `engine.yaml`, so the
    exporter and the rule engine never differ.
  - **T1 missing otherwise:** no events.
  - **T2 is used only when present.** Each kept paddle's first placement must be at or before T2
    plus the window. In a parallel placement, both are dropped if either fails.
  - **Re-placement:** a re-placement counts only after the paddle has been out of its zone for
    `exit_frames` frames. This is a separate setting (placeholder 5), not `steady_frames`.
- **Reason:** A placement that contradicts the human tags is more likely a derivation error than
  a learner's mistake. No event is safer: R8 then reports Unable to Verify, not a wrong result.
- **Affects:** P-031; R2 and R8 (Increments 11 and 12). **Assumption:** A-019. **Open question:**
  OQ-056.

### D-087 Placements are derived per paddle label, across all its tracks
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - **Per label, never per track:** annotators sometimes used several tracks of one label, with
    different IDs. Placements are therefore derived per paddle **label**, across all its tracks.
    A track split in the middle of a placement is then not mistaken for a re-placement.
  - **Overlapping tracks:** frames where two tracks of the same paddle overlap (two boxes on one
    frame) produce no event. This applies from `exit_frames` before a placement until its end. It
    is a review issue, `placement_duplicate_paddle_box`.
  - **Fixing them is Ananth's job,** because overlapping tracks also affect the training labels.
    The how-to says so.
- **Affects:** P-031.

### D-088 The gate for R8: a review record tied to one export and one set of settings
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - **The record:** R8 may use derived placements only after Arnikan has reviewed the validation
    report. The review is recorded in `annotation_export.yaml`
    `derived_placements.reviewed_for_r8`: reviewer, date, the export's `export_id` (the SHA-256 of
    its `records.jsonl`) and its `placement_settings_sha256` (a hash of every 9c setting,
    including the parallel window).
  - **Its scope:** an approval doesn't apply to another export or to other settings.
  - **Enforcement:** by the Increment 10 adapter, through `derived_placements_approved()`. It is
    built and tested in Step 9c.
  - **The engine flag `derived_placement`** enters the output contract with R8, in Increment 12.
- **Affects:** P-031, P-001; Increments 10 and 12.

### D-089 The validation report supports tuning
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:**
  - **`placement_validation.csv`,** for each video and paddle:
    - the highest overlap reached;
    - the steady frames achieved (up to 50);
    - the centre motion over the best steady window;
    - frames with the zone not visible;
    - frames with overlapping boxes;
    - the gap to T1;
    - the outcome and its reason;
    - the flags.
  - **`placement_validation.md`:**
    - the distributions of overlap, steady frames, motion and gap;
    - the count of videos with possible parallel placement;
    - the agreement with T1;
    - the no-event reasons;
    - every disagreement;
    - the `export_id` and the settings hash.
  - Ananth sends both files with the records. They contain no media.
- **Affects:** P-031.

### D-090 A frame where the zone isn't visible is unknown for a placement
- **Date / by / status:** 2026-10-16 · Arnikan · approved (it changes A-020's first version)
- **Decision:** For derived placements, a frame with exactly one box of the paddle but no visible
  zone box is **unknown**, neither in nor out of the zone.
  - It doesn't start a placement episode and doesn't end one.
  - If the paddle is in its zone on both sides of the gap, it is the same episode.
  - Only out frames count towards `exit_frames`. Unknown frames between them are skipped.
  - The not-visible frames are still counted per paddle in the validation report.
- **Reason:** otherwise a zone occlusion longer than `exit_frames` would invent a re-placement.
- **Affects:** P-031. **Assumption:** A-020.

### D-091 A possible parallel placement is enough for a Fail, once the gate is approved
- **Date / by / status:** 2026-10-16 · Arnikan · approved
- **Decision:** Derived placements flagged `possible_parallel_placement` are enough for R2 and R8
  to **Fail** with `simultaneous`. They need no extra review, but **only once the gate is
  approved** for that export and its settings, as for every derived placement (D-088). Before
  that, the Increment 10 adapter doesn't pass them on, and the rules can't use them.
- **Affects:** R2, R8 (Increments 11 and 12); P-031. **Resolves:** OQ-056.

---

### D-114 The demo uses its own config, and every demo report says DEMO ONLY
- **Date / by / status:** 2026-10-17 · Arnikan · approved
- **Decision:** the rule engine is demonstrated with `configs/rule_engine/demo/rules_demo.yaml`.
  It is a copy of `rules.yaml` in which every built rule (R1–R6, R8) is marked approved and the
  rules not built yet are disabled. The real `rules.yaml` is never changed for a demo.
  - **Marked everywhere:** the demo config states `demo: true`. Every report it produces carries
    `demo_notice`, "DEMO ONLY: rules not approved by the supervisor", and the overall flag
    `demo_only` (output contract v10). `rules.run` and `rules.demo` print the notice.
  - **Scenarios:** synthetic timelines with headers in `docs/rule_engine/demo/scenarios/`, with no
    participant data. Their expected results are in `scenarios.yaml` and checked by a test.
  - **Real interim data:** `python -m rules.demo --records …` runs the annotation records with the
    demo config. It writes reports only under the gitignored `data/rule_engine/`; they are
    development data and never committed (D-084).
- **Reason:** teammates and the supervisor need to see the built rules work, but a demo result
  must never be mistaken for an approved assessment.
- **Affects:** P-017, P-027; [demo_walkthrough.md](demo_walkthrough.md).

### D-117 The annotation exporter is a development and evaluation tool, not the runtime input
- **Date / by / status:** 2026-10-19 · Arnikan · approved
- **Decision:** keep `annotation/export_rule_engine_records.py`, `annotation/audit_rule_engine_checks.py`
  and `rules/adapters/annotation.py`. They are a **development and evaluation tool**, not the
  runtime input path.
  - **The runtime input** will be the pipeline's procedure transcript. Its format is not defined
    yet. When it is, a transcript adapter will be added alongside the existing adapter, and the
    engine core will not change.
- **Reasons:**
  1. Until the models produce output, annotated timelines are the only real procedure data for
     testing the engine, the demo and the camera-angle evidence.
  2. Running the engine on annotations gives a ground-truth baseline for the evaluation. With
     perfect perception, any disagreement with human evaluators is a rule error. Comparing
     model-based runs with this baseline shows how much error the models add.
- **Planned (not now):** once the transcript format is defined, switch the exporter to write that
  format and remove the separate annotation adapter, so that annotations and model output share
  one input path ([implementation_plan.md](implementation_plan.md), "Future").
- **Affects:** P-001, P-028, P-029, P-030, P-031, P-037.

### D-118 Tag names give paddle identity, never time order
- **Date / by / status:** 2026-10-19 · Arnikan · approved. **Resolves** the three consequences of
  A-027 listed in progress.md on 2026-10-19 (R2, Step 9c, R1/9d).
- **Decision:** under A-027, `first_paddle_*` means the apical paddle and `second_paddle_*` the
  sternal one. Wherever a rule needs "first" or "second" in time, it is computed from event times.
  - **One shared, dependency-free function:** `paddle_timing` (`rules/paddle_timing.py`), on times
    only. `paddle_order` in the procedure context (seconds, canonical events) and Step 9d's
    `gel_phase` (frames, CVAT labels) both use it, each doing its own label mapping. It gives:
    - each paddle's take and firm-placement time. For the apical paddle, the annotators' tag
      (`first_paddle_placed`) wins over its per-paddle placement; the sternal paddle has no tag,
      so only its per-paddle placement counts;
    - which paddle was taken first. An exact tie counts as apical. A paddle placed before the other
      was taken counts as first even when its own take isn't tagged;
    - the earliest known firm placement, and whether it is certain. It isn't certain when the other
      paddle's placement is unknown and that paddle could have been placed earlier.

    R1, R2, R3 and R8 use `paddle_order`, and no rule or helper reads order from tag names.
  - **R2 (order-neutral):** Pass when the paddle taken first is placed firmly before the other
    paddle is taken, whichever paddle it is; the failure codes are unchanged.
    - A sternal-first learner handling one paddle at a time passes R2; only R8 reports the order.
    - The sternal paddle taken first with its placement unknown → Unable to Verify,
      **`placement_time_unknown`**, never Fail. No tag marks the sternal placement, so its absence
      is no evidence.
    - The apical paddle taken first with its placement unseen keeps D-097 (`first_placement_not_observed`
      when both zones were visible).
    - A parallel placement still fails both R2 and R8 (D-098; OQ-059 unchanged).
  - **Step 9c (order-neutral):** each paddle is derived from its own box in its own zone,
    whatever the order. T1 (`first_paddle_firmly_on_the_chest`) cross-checks only the apical
    placement (setting `first_placement_tag_paddle`), never the order. An apical placement that
    disagrees with T1 is dropped alone; the sternal one is unaffected. Method `paddle_in_zone_v2`.
    The review gate is unchanged; the settings hash changes, so any review must name the new hash.
  - **R1 and Step 9d:** the gel phase ends at the earliest firm placement of either paddle, else at
    the earliest take of either paddle (9d: new setting `second_paddle_taken_tag`). If the other
    paddle's placement is unknown and could have been earlier, a Pass whose gel may fall after it
    becomes Unable to Verify, `placement_time_unknown`.
- **Why the old 9c dropped both placements in a sternal-first video:** `_check_tags` took T1 as
  "the earlier placement". It compared `min(first placements)` with T1 and dropped both paddles
  when they were more than 15 frames apart. With the sternal paddle first, the earliest placement
  is the sternal one and T1 is the apical one, so they always disagreed.
- **Interim check (interim, partial backups, not representative):** the rule results did not
  change. Nothing is tuned or concluded from the interim backups; they are incomplete.
- **Review additions (Arnikan, 2026-10-19):**
  - **Both paddles taken together:** both takes within `simultaneous_window_seconds` of each other
    → R2 Fail `simultaneous`, whichever is named first; the apical tie-break never decides it.
  - **A take deduced from a placement:** when the paddle taken first is deduced from its placement
    (its take isn't tagged), R2 carries the flag **`take_order_from_placement`**.
  - **Step 9d and the helper agree:** both use `paddle_timing`, and tests check the same gel-phase
    end on the same timelines.
  - **Step 9c settings:** placeholders, not tuned (OQ-018).
- **Notes (Arnikan, 2026-10-19):**
  - **Step 9d respects the 9c gate.** The export (version 4) never uses 9c placements, so it
    doesn't depend on the gate: the gel phase ends at the apical tag, else the earliest take, and
    the sternal placement time is unknown (the phase is flagged `placement_time_unknown` when it
    could have been earlier; R1 then gives Unable to Verify for gel that may fall after it). Only
    past the 9c gate does the adapter end the phase at the earliest firm placement of either
    paddle, and the zones' gel status can then only become more cautious. The exporter can't apply
    the gate itself: `export_id` is the hash of the records, so an export that depended on its own
    review would change its own ID.
  - **The remaining readers that took order from the names:** R3's missing-placement window and
    R8's placement phase now start at the earliest take of either paddle (R8's ends, without
    `paddles_firmly_on_chest`, at the later of the two takes). R8's off-by-default fallback (D-014)
    assumes only that the paddle taken first was also placed first, and applies only when that is
    the apical one.
- **Affects:** R2 (P-032), R1 (P-038), R3 (P-035), R8 (P-015), Step 9c (P-031), Step 9d (P-037);
  the annotation adapter; the output contract (v13). **Assumption:** A-027.

## Working method

### D-063 A rule that raises an error is recorded, never skipped
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:**
  - A registered rule that raises an exception, or returns something invalid (not an outcome, the
    wrong rule ID, or evidence outside the timeline), gets the result **`engine_error`**,
    including the error message.
  - Every other rule is still evaluated.
  - Rules that depend on it are **not evaluable because of it**.
  - It makes the overall result **incomplete**, never Pass.
- **Reason:** One broken rule must not stop the assessment (D-002), and must not disappear
  silently from the report.
- **Exception kept on purpose:** a rule configured by `implementation: module:function` (the
  shared contract in `docs/contracts.md`) that breaks the contract still stops the run, as the
  shared contract test requires. Malformed input and invalid config also still stop the run
  (P-002, D-049).
- **Affects:** all rules; P-017, P-026; Increments 7 and 8.

### D-064 Rules register themselves next to their logic
- **Date / by / status:** 2026-10-14 · Arnikan (brief §3) · approved
- **Decision:** A rule is a Python function marked `@rule("A3", requires=(...))`, declaring its
  ID and the events it reads. The engine discovers every `*_rules` module in `rules/`, so adding
  a rule needs no engine change. Display order, status, dependencies and clinical values stay in
  `rules.yaml` (D-005, D-006).
- **Load-time checks (2026-10-14, Arnikan):** when the engine loads, the registered rules must
  match `rules.yaml`. Each mismatch is a clear error with a code, and no assessment is produced:
  - an approved rule with no registered implementation (and no implementation path) is an error
    (`approved_rule_not_registered`), **not** a pending result;
  - two different implementations for one rule ID is an error naming both locations
    (`duplicate_rule_registration`);
  - a registered rule ID that is not in the **full catalogue** in `configs/rules.yaml` is an
    error, probably a typo (`registered_rule_not_in_config`). This is checked against the
    catalogue whatever config is being assessed, so copying the config elsewhere cannot hide an
    unknown ID. A smaller config (for example a one-rule test config) only decides which rules
    are evaluated; registered rules outside it are simply not run, and that is not an error;
  - an event the rule declares must exist in the vocabulary (`unknown_required_event`).
- **Affects:** all rules; P-026; Increment 7. **Resolved:** OQ-043.

### D-022 The shared contract test is updated as rules change
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** The rule count in `tests/test_pipeline_contracts.py` was changed from 14 to 16.
  It is updated whenever rules are added or removed, and every change is logged.
- **Alternatives considered:** Generalising the test (AI recommendation), rejected.

### D-026 No Claude attribution in commits
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** Commit messages carry no Co-Authored-By or other AI attribution. AI use is
  disclosed in [ai_usage_log.md](ai_usage_log.md). Commit messages are shown before
  committing.

### D-075 Commit and push only on explicit instruction
- **Date / by / status:** 2026-10-14 · Arnikan · approved
- **Decision:** The agent commits only when Arnikan explicitly tells it to commit, and pushes
  only when explicitly told to push (`feature/rule-engine` only). This includes
  documentation-only commits. It replaces every earlier commit rule. Still in force: the commit
  message is shown before committing, and no commit carries Claude attribution (D-026).
- **Reason:** Arnikan controls what enters the history and the remote. The OQ-046 decision was
  committed as a separate commit without its message being shown first.
- **Recorded in:** `agent_brief.md` (section 6, rule 7), `implementation_plan.md` (section C),
  and the agent's memory.

### D-046 Environment and dependencies
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** All commands run in `.venv` (Python 3.11). No new heavy dependencies. Work
  happens on the `feature/rule-engine` branch.

### D-048 Charging-sound packages are not installed locally
- **Date / by / status:** 2026-10-10 · Arnikan · approved
- **Decision:** The one charging-sound test that is skipped locally is run by CI.
- **Resolved:** OQ-031.
