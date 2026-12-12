# Rule engine output contract

**Report version:** 17
**Contract date:** 2026-10-14 · **Owner:** Arnikan · **For:** Sanjeevan (feedback module and app)

This is what the rule engine hands over: the structure of its JSON report, every possible overall
result and rule result, and every flag and code the feedback module may receive. It is
**versioned** (D-070):
- `report_version` (in `rules/render.py`) and this document's version go up together, with a
  line in the changelog below, whenever a report field or a code (overall result, rule kind,
  flag, anomaly, failure code or rejection) is **added, removed or renamed**, or its **meaning
  changes**.
- A code listed here as **planned** becoming built does **not** change the version; only its
  status here changes.

A test fails if the two versions disagree, or if a code exists in the engine or in
decision_flow.yaml but not here.

**Status of this rule:** interim until Sanjeevan confirms it (OQ-045).

Related: [decision_flow.yaml](decision_flow.yaml) (where each code is produced),
[anomalies.md](anomalies.md) (the technical code catalogue), [pathways.md](pathways.md) (worked
examples), [open_questions.md](open_questions.md) (undecided items).

## Changelog

| Version | Date | Change |
|---|---|---|
| 1 | 2026-10-14 | First version (Increment 9) |
| 2 | 2026-10-14 | Two timeline anomalies added (Increment 9a, D-071): `count_violation` and `paddle_identity_conflict`. Both may appear in `overall.timeline_anomalies` and make the overall result Incomplete (D-072). The settings `expected_counts.*` appear in `configuration.placeholders` and `configuration.undecided`. No field was added, removed or renamed |
| 3 | 2026-10-17 | `context.header` gains two fields (Increment 10): `visibility` (each placement zone's visible intervals in seconds, `{"region:apical_zone": [[start, end], ...]}`, D-092) and `flags` (a list; `annotation_coverage_assumed` for annotation data). The rule flag `annotation_coverage_assumed` is now built: every result of an annotation timeline carries it, and `development_data` is then true (D-066). `context.zone_visibility` is unchanged (the whole-recording status) |
| 4 | 2026-10-17 | **Meaning changed:** `no_shock` now means no shock seen on the screen. The shock time is never inferred (D-093), so a paddle removal no longer gives a shock time. `shock_time_from_removal` and `command_before_removal` appear only if `shock_time_fallback` is set to `removal`, which is not the decided setting. **New region:** `screen` (the defibrillator screen, D-094) appears in `context.zone_visibility`, `context.header.coverage` and `context.header.visibility`. R2 is implemented (Increment 11), so `simultaneous` and `taken_before_first_placed` are now built. **New failure code** `first_placement_not_observed` (R2, D-097). It replaces the planned "first missing" code, which is removed, because R2 never produces it. R2 still reports `pending` until it is approved |
| 5 | 2026-10-17 | **Two rule flags added** (R8, Increment 12): `possible_parallel_placement` is the **shared cause flag**. One parallel placement fails both R2 and R8 with `simultaneous`, and both results carry it, so the feedback can explain that one action caused both (D-098). `derived_placement` marks a result resting on placements derived from the boxes (D-088). R8 is implemented, so `wrong_order` (R8), `placement_missing`, `contradictory` and `inferred_fail_policy_undecided` are now built. R8 still reports `pending` until it is approved |
| 6 | 2026-10-17 | **Rule flag added** (R5, Increment 13): `order_not_checked`. R5 checked the shock's presence but not its order, because the steps that must precede it are not set yet (OQ-013), or one of them was not observed. Like `timing_not_checked`, it makes the overall result Incomplete, never Pass, under the new category "order not checked" in `overall.incomplete` (D-100). R5 is implemented, so `missing` (R5) and `wrong_order` (R5) are now built. R5 still reports `pending` until it is approved |
| 7 | 2026-10-17 | **Field added:** each entry of `configuration.timing_limits` gains `no_limit` (true or false). `no_limit: true` with an approver is a decision that no time limit applies: the rule passes fully, without `timing_not_checked` (D-103). `value: null` with `no_limit: false` still means "not decided yet" (D-062). R6 is implemented (Increment 14), so `removed_before_shock`, `missing` (R6) and `too_late` (R6, only once an approved limit is exceeded) are now built. `paddles_removed_after_shock` doesn't prove a shock (D-104). R6 still reports `pending` until it is approved |
| 8 | 2026-10-17 | **Rule flag added** (R3/R4): `inferred_from_removal`. A Pass – Inferred from the paddle removal, which can happen without a successful shock (A-021, D-107). **New regions:** `apical_paddle` and `sternal_paddle` (each paddle's visibility, R4's coverage, D-108) appear in `context.zone_visibility`, `context.header.coverage` and `context.header.visibility`. R3 and R4 are implemented (Increments 15-16), so `placed_after_shock`, `missing` (R3), `before_placement` and `not_pressed` are built. `contradictory` and `order_not_checked` can also come from R4. R3 and R4 still report `pending` until they are approved |
| 9 | 2026-10-17 | **Failure code added** (R1): `after_placement`, gel applied only after the first paddle placement (D-109). **Rule flag added:** `derived_gel_application`, a result resting on a gel application derived from the boxes (D-111). **New regions:** `apical_gel` and `sternal_gel` (whether gel on that zone could have been seen; set only past the 9d gate, D-112) appear in `context.zone_visibility` and `context.header.coverage`. **Meaning changed:** R1's `applied_once` and `missing` are now per zone (one gel application on each placement zone, D-110). R1 is implemented (Increment 17), so `applied_once`, `outside_time_period` and `missing` (R1) are built. R1 still reports `pending` until it is approved |
| 10 | 2026-10-17 | **Field added:** `demo_notice` (string or null). A report made with a demo config says "DEMO ONLY: rules not approved by the supervisor"; otherwise it is null. **Overall flag added:** `demo_only`, on every overall result from a demo config (D-114). Feedback must never treat a demo report as an assessment |
| 11 | 2026-10-19 | **Three flags removed** (D-115): `shock_time_from_removal` and `command_before_removal` (the shock time is never taken from the paddle removal; the `shock_time_fallback` setting is gone) and `inferred_from_removal` (R3 and R4 no longer infer from the removal: it doesn't show that a shock was delivered). R3 and R4 infer only from the shock on the screen; without a shock time they are Not evaluable because of R5 |
| 12 | 2026-10-19 | **Rule flag removed:** `inferred_fail_policy_undecided`. **Rule flag added:** `one_zone_in_view` (R8). R8 has no one-zone inference any more: with only one zone in view it is Unable to Verify, never Pass – Inferred, because the first-placement tag is the apical placement under the team's working definition (A-027, D-116). **Meaning changed:** `contradictory` now comes from R4 only; R8's `wrong_order` only from two observed placements. The settings `inferred_fail_outcome` and `placement_match_window_seconds` no longer appear in `configuration` |
| 17 | 2026-12-11 | **Branch `feature/rules-without-regions` (D-138). Rule flag added:** `region_not_checked`: the result needed a frozen region (a placement zone, a paddle or a gel zone), whose coverage is `unknown`. A direct-evidence Pass that also rests on something not happening there stays a Pass, flagged; **new `overall.incomplete` category** "region not checked", so the overall result is Incomplete, never Pass. A missing or wrong-place step there stays Unable to Verify. **R1 and R8 are switched off**: they don't appear in `rules` or `feedback` |
| 16 | 2026-11-24 | **Rule flag added:** `second_shock_not_ruled_out` (R5, D-132): the shock was confirmed on the screen, but the screen was not in view throughout the placement-to-removal window (D-101), so a second shock can't be ruled out. A data anomaly, not a learner action: the Pass stays and the flag doesn't block an overall Pass. **`correct_occurrence_unseen` now also on Passes** that rest on an absence (R1, R2, R6, R8, D-132; A8, D-130) |
| 15 | 2026-11-24 | **Rule flag added:** `correct_occurrence_unseen` (shared, D-128): a wrong-place or wrong-time Fail is withheld because the window where a correctly placed occurrence would have had to be was not clearly observed (audio not clear, a region not in view, or a low-confidence event there); the result is Unable to Verify, the window is named in the reason and in the timestamps `unseen_window_start` and `unseen_window_end`. **`contradictory` extended to R3** and to R4 `before_placement` with the shock confirmed on the screen (D-129) |
| 14 | 2026-11-09 | **Rule flags added:** `timing_uncertain` (a limit straddled by segment-timed audio, D-125) and `order_partially_checked` (some steps' order not checked, D-123); both are shared and used by the audio rules. **New region:** `audio` (where a spoken command would have been recognised, the clear-audio intervals, D-122) appears in `context.zone_visibility`, `context.header.coverage` and `context.header.visibility`. Without a stated audio coverage, a missing command is `unknown`, never `covered`, even when `analyses_run.audio` is true. **Meaning changed (D-121):** without a shock time, R3, R4 and R6 still judge the part that needs none. `missing` (R3) and `not_pressed` (R4, when the paddles were placed) can now come without a shock time; R6 never fails without one. With no firm placement observed and R3 not passing by inference, R4 and R6 are `not_evaluable` with `blocked_by` R3, never `not_pressed` or `missing` (D-119); when R3 is Pass – Inferred (D-102) they are judged normally. A `not_evaluable` result may cite the evidence of the parts that were checked |
| 13 | 2026-10-19 | **Rule flags added:** `placement_time_unknown` (R2, R1) and `take_order_from_placement` (R2). Both paddles taken within `simultaneous_window_seconds` fail R2 `simultaneous`, whichever is named first. Paddle order now comes from event times, never from the tag names (A-027, D-118). **Meaning changed:** R2 judges the paddle taken first, whichever it is (a sternal-first learner handling one paddle at a time passes R2); R1's gel phase ends at the earliest firm placement of either paddle. R3's missing-placement window and R8's placement phase start at the earliest take of either paddle; R8's off-by-default fallback applies only when the apical paddle was taken first |

## How to get the report

- **Python:** `from rules.engine import assess; from rules.render import report` then
  `report(assess(events, config, header=header))`.
- **Command line:** `python -m rules.run --events timeline.json [--header header.json]
  [--output report.json]`. Exit code 0 means a report was written. Exit code 2 means no
  assessment was possible (see "Errors" below), and no report is written.
- **The pipeline:** `pipeline/run.py` still uses the shared `RuleResult` list (one entry per rule,
  as before). It will include this report once it calls `assess()` (OQ-017).

## Structure

| Key | Type | Meaning |
|---|---|---|
| `report_version` | int | The version of this contract (1) |
| `kind` | string | Always `rule_engine_report` |
| `development_data` | bool | `true` when the results come from annotation data and are **not a real assessment** (D-066). Feedback must not be shown to a learner as an assessment |
| `demo_notice` | string or null | "DEMO ONLY: rules not approved by the supervisor" when the report comes from a demo config (v10, D-114); otherwise null. Never show a demo report to a learner as an assessment |
| `overall` | object | The overall result and its explanation (below) |
| `rules` | list | One entry per enabled rule, in report (display) order |
| `timeline` | object | The evidence used: events, excluded low-confidence events, anomalies, unknown/unused/unresolved labels, sources |
| `context` | object | Header, key times (`anchors`: shock, placements, commands), command resolutions, zone visibility |
| `configuration` | object | Placeholder and undecided settings, clinical limits with approval, rule statuses. Each `timing_limits` entry has `value`, `no_limit` (v7: an approved "no limit", D-103), the approval fields and `approved` |

**`overall`:**
- `result`;
- `summary`: one plain sentence;
- `decided_by`: the policy step or setting;
- `flags`;
- `timeline_anomalies`;
- `deciding`: the rules that decided the result;
- `mistakes`: every Fail, each a named mistake with its `failure_code` and `title`;
- `incomplete`: each rule keeping the result from being complete, with its `category`;
- `unverified`.

Each entry in these lists has `rule_ids` (R7 and A6 appear once, as `["R7", "A6"]`), `kind`,
`reason`, `failure_code`, `title` and `category`.

**Each `rules` entry:**
- `rule_id`, `title`;
- `kind`;
- `status`: the shared `RuleResult` status;
- `evaluated`, `passed`;
- `reason`;
- `shared_reason`: the reason with code, kind and flags appended, as in the pipeline;
- `failure_code`;
- `evidence`: event IDs;
- `timestamps`;
- `flags`;
- `blocked_by`: for not evaluable;
- `timing_checked`: `true`, `false`, or `null` when the rule has no time limit.

### Example (trimmed)

Generated by a real engine run. A1, A3, R7/A6 and A7 were approved for the example; the other
rules are pending. Audio was analysed, the shock was at 30 s, "stand clear" was said at 26.5 s,
the restart command at 33 s, and there was no "oxygen away" command.

```json
{
  "report_version": 17,
  "kind": "rule_engine_report",
  "development_data": false,
  "demo_notice": null,
  "overall": {
    "result": "fail",
    "summary": "Fail: A1 failed",
    "decided_by": "any evaluated rule Fail (D-001)",
    "flags": [],
    "timeline_anomalies": [],
    "deciding": [
      {"rule_ids": ["A1"], "kind": "fail", "failure_code": "missing", "title": "Oxygen away", "...": "..."}
    ],
    "mistakes": [
      {"rule_ids": ["A1"], "kind": "fail", "failure_code": "missing", "title": "Oxygen away",
       "reason": "oxygen away: no confident oxygen_away_command (coverage covered, header.analyses_run; decided by coverage_policy.outcomes.covered)",
       "category": ""}
    ],
    "incomplete": [
      {"rule_ids": ["R1"], "kind": "pending", "category": "rules not yet approved", "...": "..."},
      {"rule_ids": ["R7", "A6"], "kind": "pass_direct", "category": "timing not checked",
       "reason": "shock to restart: timing not checked: no approved limit", "...": "..."}
    ],
    "unverified": [
      {"rule_ids": ["A7"], "kind": "not_evaluable", "reason": "not evaluable because of A1 (fail)", "...": "..."}
    ]
  },
  "rules": [
    {"rule_id": "A1", "title": "Oxygen away", "kind": "fail", "status": "fail", "evaluated": true,
     "passed": false, "failure_code": "missing", "evidence": [], "flags": [], "blocked_by": null,
     "timing_checked": null, "reason": "oxygen away: no confident oxygen_away_command (...)",
     "shared_reason": "oxygen away: no confident oxygen_away_command (...) [failure code: missing]",
     "timestamps": {}},
    {"rule_id": "R7", "title": "Compressions restarted promptly after shock", "kind": "pass_direct",
     "status": "pass_direct", "evaluated": true, "passed": true, "failure_code": null,
     "evidence": ["ev_restart"], "timestamps": {"seconds": 3.0}, "flags": ["timing_not_checked"],
     "blocked_by": null, "timing_checked": false,
     "reason": "shock to restart: timing not checked: no approved limit",
     "shared_reason": "shock to restart: timing not checked: no approved limit [timing not checked; flags: timing_not_checked]"},
    {"rule_id": "A7", "title": "Correct sequence of audio commands", "kind": "not_evaluable",
     "status": "unable_to_assess", "evaluated": true, "passed": false, "failure_code": null,
     "evidence": [], "flags": [], "blocked_by": "A1", "timing_checked": null,
     "reason": "not evaluable because of A1 (fail)", "timestamps": {},
     "shared_reason": "not evaluable because of A1 (fail) [not evaluable]"}
  ],
  "timeline": {"events": ["..."], "excluded": [], "anomalies": [], "unknown_labels": [],
               "unused_labels": [], "unresolved_labels": [], "sources": ["audio", "video"]},
  "context": {"header": {"recording_id": "P03_LL", "camera_angle": "LL", "duration_seconds": 95.0,
                         "analyses_run": {"video": true, "audio": true}, "coverage": {},
                         "visibility": {}, "flags": []},
              "anchors": {"shock": {"time": 30.0, "event_id": "ev_shock", "flags": [], "...": "..."}},
              "resolutions": [], "zone_visibility": {"...": "..."}},
  "configuration": {"placeholders": ["..."], "undecided": ["..."], "timing_limits": {"...": "..."}, "rules": ["..."]}
}
```

### Paddle tag names (A-027)

Under the team's working definition (A-027), `first_paddle_*` means the apical paddle and `second_paddle_*` the sternal paddle. The names give identity only. Every
"first" or "second" in a reason, a code or a flag is by time, computed from the event times (D-118).

## Overall results

| Result | Status | Meaning for feedback |
|---|---|---|
| `pass` | decided | Every rule was evaluated and passed, with timing checked, and the timeline needs no review |
| `fail` | decided | At least one evaluated rule failed. `mistakes` lists each one. Also produced by the Unable-to-Verify setting once it is decided as Fail; then `mistakes` is empty and `decided_by` names the setting |
| `incomplete` | decided | Not everything could be assessed: pending rules, an assumed result, an engine error, timing not checked, a region not checked (D-138), a timeline needing review, or no rule evaluated. `incomplete` lists each rule and why. **Never present as Pass** |
| `faculty_review` | undecided (OQ-002) | Only once `unable_to_verify_outcome` is decided as `faculty_review`: no Fail and nothing incomplete, but some steps could not be verified |
| `unable_to_verify` | interim (OQ-002) | The same situation while that setting is still undecided. It will become `fail` or `faculty_review` when decided |

## Rule result kinds

| Kind | Shared status | Status | Meaning |
|---|---|---|---|
| `pass_direct` | `pass_direct` | decided | The step was observed and is correct |
| `pass_inferred` | `pass_inferred` | decided | Accepted through an approved inference (for example R3 from the shock on the screen); `evidence` names the supporting event |
| `fail` | `fail` | decided | The evidence clearly shows the mistake; `failure_code` names it |
| `unable_to_verify` | `unable_to_assess` | decided | The evidence is missing, unclear or low-confidence; not the learner's fault (D-004) |
| `not_evaluable` | `unable_to_assess` | decided | Could not be judged because of another step; `blocked_by` names it. A step fails only on its own evidence, and every part that can still be judged is checked (D-119) |
| `pending` | `unable_to_assess` | decided | The rule is not yet approved by the supervisor |
| `assumed` | `unable_to_assess` | decided | R8 by the apical-first fallback: to be checked by the evaluator (D-060) |
| `engine_error` | `unable_to_assess` | decided | The rule crashed; `reason` holds the error. A software problem, never feedback for the learner (D-063) |

## Codes

**Status:**
- **built:** produced today.
- **planned:** produced once the rule or step that raises it is built.
- **interim:** the current behaviour until a decision.
- **undecided:** marks a case whose policy is still open.

### Flags on rule results (`rules[].flags`)

| Code | Status | Meaning for feedback |
|---|---|---|
| `low_confidence_evidence` | built | The event may have happened, but was detected with low confidence. Unable to Verify, never Fail |
| `coverage_policy_undecided` | undecided (OQ-001) | Whether the event could be observed is unknown; interim Unable to Verify |
| `timing_not_checked` | built | No approved time limit, so only presence and order were checked. The overall result cannot be Pass (D-062). Never raised for an approved "no limit" (D-103) |
| `limit_not_approved` | built | A time limit exists but is not approved, so it was not used (D-061) |
| `order_not_checked` | built (v6) | Only presence was checked, not the order. For R5 (until Increment 26): the shock was seen, but the steps that must come before it were not set; R5 no longer raises it, since its `preceding_steps` is retired (D-123). For R4: no placement was observed, so the press couldn't be checked against it. The overall result cannot be Pass (D-100) |
| `no_shock` | built (meaning changed in v4) | No shock was seen on the screen, so there is no shock time; it is never inferred (D-093). Shock-dependent rules are Not evaluable because of R5 |
| `multiple_shocks` | built | Two or more shocks; no shock time was chosen (also a timeline anomaly) |
| `multiple_candidates` | built | Several events could give a key time; the earliest was used |
| `command_near_shock` | built | A "resume compressions" command was too close to the shock to tell continue from restart |
| `no_shock_time` | built | No shock time, so a command or the restart could not be placed |
| `unresolved_commands` | built | An ambiguous command could not be classified, so the continue or restart time may be incomplete |
| `start_command_before_shock` | built | "Start compressions" was said before a confirmed shock; it does not count as the restart (D-025) |
| `placement_missing` | built (R8) | R8: a paddle's zone was in view during the placement phase but its placement was not observed, so the order cannot be judged; R3 reports the missing placement (D-058) |
| `contradictory` | built (R3, R4, A11) | The evidence contradicts itself, so Unable to Verify: R4's buttons pressed only after the shock on the screen; or, with the shock confirmed on the screen as an inference source, R3's paddles tagged firmly on the chest only after it, or R4's press only before the placement (D-129, v15); or A11's charging tone detected only after the shock, or not at all although the audio was clear up to it, while the shock on the screen shows the defibrillator was charged (D-139). (R8 no longer raises it, v12) |
| `region_not_checked` | built (v17, branch only) | The step needed a placement zone, a paddle or a gel zone in view, and those regions are frozen on this branch (no region visibility in the model output yet, D-138). A Pass stays a Pass but the overall result is Incomplete ("region not checked"); a missing or wrong-place step there is Unable to Verify, never Fail |
| `second_shock_not_ruled_out` | built (v16) | R5: the shock was confirmed, but the screen was not in view from the placement to the removal (D-101), so a second shock can't be ruled out (D-132). The Pass stays; the flag doesn't block an overall Pass |
| `correct_occurrence_unseen` | built (v15) | A wrong-place or wrong-time Fail was withheld: the step was seen in a wrong place (or time), but the window where a correct occurrence would have had to be was not clearly observed (D-128). Unable to Verify; the window is in the reason and in the timestamps `unseen_window_start` and `unseen_window_end`. Raised by A1–A4, A7, A8, A9, A10, R7/A6, R1, R2, R3, R4, R6, R8 and S1. Since v16 also when a Pass rests on an absence that wasn't clearly observed (D-130, D-132) |
| `derived_gel_application` | built (v9) | R1: the result rests on a per-zone gel application derived from the annotated hand and zone boxes (only past the 9d gate, D-112), not on a tag |
| `one_zone_in_view` | built (v12) | R8: only one placement zone was in view, so which paddle went first can't be established; Unable to Verify (D-116) |
| `placement_time_unknown` | built (v13) | R2 or R1 could not be judged because a paddle's placement time is unknown: for R2 the sternal paddle was taken first and nothing shows when it was placed; for R1 the gel may have come after a placement whose time is unknown. Unable to Verify, never a Fail or a Pass (D-118) |
| `timing_uncertain` | built (v14) | A time limit couldn't be judged: segment-timed audio commands (each anywhere in its Whisper segment) give shortest and longest possible durations on both sides of the limit. Unable to Verify, never Fail or Pass (D-125) |
| `order_partially_checked` | built (v14) | Some steps' order couldn't be checked (a step unseen, or two commands in one Whisper segment); the rest was checked. Like `order_not_checked`, the overall result can't be Pass (D-123) |
| `take_order_from_placement` | built (v13) | R2: which paddle was taken first was deduced from its placement, because its take isn't tagged (it was placed before the other paddle was taken). The result stands; the flag shows the deduction (D-118) |
| `possible_parallel_placement` | built (v5) | **Shared cause flag.** Both paddles were placed at the same time, a learner mistake seen in the derived placements (only once the gate is approved). It appears on **both R2 and R8**, each failed with `simultaneous`. They are separate checklist criteria, but **one action caused both failures**, so the feedback can say so (D-098). Whether this counts as one mistake or two is OQ-059 |
| `derived_placement` | built (v5) | The result rests on a paddle placement derived from the annotated boxes by the exporter (direct evidence, method recorded), not on a tag (D-081, D-088) |
| `annotation_coverage_assumed` | built (v3) | The timeline comes from annotation data (its header is flagged so). Every result carries it, and the report is development data, not an assessment (D-066) |

### Flags on the overall result (`overall.flags`)

| Code | Status | Meaning for feedback |
|---|---|---|
| `timeline_needs_review` | built | The recording's data has a problem (`overall.timeline_anomalies`). The result is never Pass (D-065, D-069) |
| `development_data` | built | Not a real assessment (D-066) |
| `overall_policy_undecided` | interim (OQ-002) | `unable_to_verify` because the policy is not decided yet |
| `no_rules_evaluated` | built | No rule was evaluated; Incomplete (D-068) |
| `demo_only` | built (v10) | The report comes from a demo config: its rules are not approved by the supervisor. Not an assessment (D-114) |

### Timeline anomalies (`timeline.anomalies[].code`, `overall.timeline_anomalies`)

| Code | Status | Meaning for feedback |
|---|---|---|
| `mixed_evidence_sources` | built | One event comes from both human annotation and a model |
| `unknown_labels_present` | built | Some labels are not recognised (a possible naming mismatch) |
| `count_violation` | built (v2) | An event appeared more (or fewer) times than expected, for example two paddle removals. `details` gives the `event`, `expected` and `found` counts. For events expected once, `possible_duplicates` lists pairs "possibly the same incident detected twice". **Not a learner mistake**: no rule fails because of it. It blocks an overall Pass (`timeline_needs_review`, D-072) |
| `paddle_identity_conflict` | built (v2) | Two or more placements of one paddle and none of the other: the paddle identity was probably swapped or lost. Not a learner mistake. It blocks an overall Pass (`timeline_needs_review`, D-072) |

(`multiple_shocks` is listed above.)

### Failure codes (`rules[].failure_code`, `overall.mistakes[].failure_code`)

All are **planned**: they appear once the rule that raises them is built (Increments 11 to 23,
[rules_status.md](rules_status.md)). **D-128 (v15):** every wrong-place or wrong-time code below
also needs clear evidence over the window where a correct occurrence would have had to be;
otherwise the result is Unable to Verify, `correct_occurrence_unseen`.

| Code | Status | Rules | Meaning for feedback |
|---|---|---|---|
| `missing` | built (R1, R3, R5, R6, A1–A4, A9, A10, A11, R7/A6; the others planned) | R1, R3, R5, R6, A1–A4, A9, A10, A11, R7/A6 | The required step or command was not done. For R1: no gel on either zone, while it could have been seen (D-113). For R3: the paddles were not seen firmly on the chest, no inference applied, and both placement zones were visible from first paddle taken to the shock (D-106). For R5: no shock on the screen while the screen was visible throughout the window from paddles firmly on chest to paddles removed (D-101). For R6: no paddle removal while both placement zones were visible from the shock to the end of the recording (D-104) For A1 and A3: no command while the audio was clear (stated clear-audio intervals, D-122), before the shock or, without a shock time, in the whole recording. For R7/A6: no restart command while the audio was clear from the shock to the end of the recording. For A11: no shock time and no charging tone while the audio was clear throughout the recording (with a shock on the screen, A11 never fails, D-139) |
| `applied_once` | built (R1) | R1 | Gel applied to one placement zone only: the other zone had none, although it could have been seen (D-110, D-113) |
| `after_placement` | built (R1, v9) | R1 | Gel applied only after the first paddle was placed. A shock without gel harms the patient (D-109) |
| `outside_time_period` | built (R1) | R1 | The two gel applications were further apart than the approved period (unset now, so not produced yet) |
| `simultaneous` | built (R2, R8) | R2, R8 | Two actions happened at the same time where order matters. A parallel placement gives it on **both** R2 and R8, each carrying the cause flag `possible_parallel_placement` (D-091, D-098) |
| `taken_before_first_placed` | built (R2) | R2 | The other paddle was taken before the paddle taken first (by time, whichever it is) was placed (D-118) |
| `first_placement_not_observed` | built (R2, v4) | R2 | The apical paddle was taken first, and no placement of it was seen between the two takes, although both placement zones were in view throughout. **Either the paddles were placed in parallel, or the second paddle was taken before the first was placed** (A-019, D-097). Once the derived-placement gate is approved, a parallel placement is reported as `simultaneous` instead (D-091) |
| `wrong_order` | built (R8, A4, A7, S1) | R8, A4, A7, S1 | Steps or commands in the wrong order (R5 no longer raises it: its `preceding_steps` is retired, D-123). For R8: the sternal paddle was placed before the apical, with both placements observed (D-116) For A4: stop said before every continue, with clear audio from the continue to the shock (D-027, D-128). For A7: the commands heard break A7's own relations in the procedure order; the minimum set of misplaced commands is named, as one mistake (plan section 4), with clear audio where each would have been correct (D-128). For S1: observed steps out of order on the relations no other rule owns, derived per recording (D-126, OQ-078) |
| `not_in_zone` | planned | R3 | A paddle was outside its approved zone. Not produced until the supervisor approves the chest regions (OQ-012); until then R3 checks placement timing and presence only (D-106) |
| `placed_after_shock` | built (R3) | R3 | Paddles placed firmly on the chest only after the shock on the screen (D-106), with both zones in view from the first paddle taken to the shock (D-128). Only when the shock is not an inference source: otherwise `contradictory` (D-129) |
| `before_placement` | built (R4) | R4 | Buttons pressed before the paddles were placed (D-108) |
| `not_pressed` | built (R4) | R4 | Buttons not pressed, although both paddles were visible from the placement to the shock (D-108). Not produced while either inference source is listed (D-107, OQ-061) |
| `removed_before_shock` | built (R6) | R6 | Paddles removed before the shock on the screen: a removal tagged more than `removal_before_screen_tolerance_seconds` before it (the screen may lag the discharge, D-105), or (once the gate is approved) a derived placement that ended before it, flagged `derived_placement` (D-104) |
| `after_shock` | built (A1, A3, A4, A9, A10) | A1, A3, A4, A9, A10 | The command came only certainly after the shock on the screen (a segment overlapping the shock, or within the cross-modal tolerance, is a tie, never after, D-125), and none was heard before it while the audio was clear where a correct one would have been (D-128) |
| `wrong_stage` | built (A2) | A2 | "Continue compressions" said only certainly after the shock on the screen (a resume phrase there is the restart, P-011), with clear audio from the start to the shock (D-128) |
| `before_shock` | built (R7/A6) | R7/A6 | The start command was said only certainly before the shock on the screen, and none after it while the audio was clear from the shock to the end of the recording (D-122); a start before the shock is not the restart (D-025, D-053) |
| `too_late` | built (R6, R7/A6) | R6, R7/A6 | Done after the approved delay. For R6: the paddles were removed later than an approved `shock_to_removal_seconds` (unset now, so not produced yet). For R7/A6: even the shortest possible time from the shock to the restart command exceeds an approved `shock_to_compressions_seconds` (unset now, so not produced yet; D-125) |
| `pre_shock_pause` | built (A8) | A8 | The pause from "Stop CPR" to its end took longer than 5 s, even at its shortest possible length (D-125); mistake label "Pre-Shock Pause". The end is the restart ("Start CPR", as approved) or the shock on the screen, a config value until the supervisor decides (OQ-076) |
| `unspecified` | built | shared-contract path rules | A rule plugged in through the old `module:function` path reported a Fail without a code |

### Errors: no report is produced

These stop the run, so the feedback module never receives them in a report. `rules.run` prints
them and exits with code 2. It does the same, without a code, when a file cannot be read or is
not valid JSON. In Python, they are raised as `rules.errors.TimelineError` or
`rules.errors.RegistryError` (a `ConfigError`), each with a `.code`. Other configuration errors
are `ConfigError` with a message and no code.

| Code | Status | Meaning |
|---|---|---|
| `invalid_observations` | built | An ARTS observations file (arts_master.json) is not valid: version, timebase, references, IDs, times or cameras (D-137) |
| `not_a_list` | built | The timeline is not a list of events |
| `not_an_event` | built | An item is not a valid event |
| `missing_event_id` | built | An event has no ID |
| `duplicate_event_id` | built | Two events share an ID |
| `multiple_camera_angles` | built | Events from more than one camera angle |
| `multiple_recordings` | built | Events from more than one recording |
| `no_confidence_threshold` | built | An event's source has no confidence threshold |
| `invalid_header` | built | The timeline header is malformed |
| `header_mismatch` | built | The header contradicts the events |
| `approved_rule_not_registered` | built | An approved rule has no implementation |
| `registered_rule_not_in_config` | built | A registered rule ID is not in the catalogue |
| `duplicate_rule_registration` | built | Two implementations for one rule ID |
| `unknown_required_event` | built | A rule needs an event that is not in the vocabulary |
