# Presentation notes: the ARTS rule engine (progress and clarifications)

**For:** Arnikan, presenting to both supervisors (computer engineering and the medical faculty) ·
**Date:** 2026-12-11, for the meeting on 2026-12-12 · **About 20 minutes of talk, then questions.**

Speaker notes, slide by slide. Numbers are from the branch `feature/audio-rules` as committed on
2026-12-11. IDs point to [decisions.md](decisions.md) (D-), [open_questions.md](open_questions.md)
(OQ-) and the decision points in [pathways.md](pathways.md) (P-).

---

## 1. Title and my role (1 min)
- "The ARTS rule engine: turning what the models see and hear into an assessment of each step."
- My role: annotation lead (the CVAT annotations and their export for the rule engine) and rule
  engine lead (its design, the decisions, the rules and their validation).
- Purpose of today: show the progress, and ask for decisions I can't make myself.

## 2. Where the rule engine sits (2 min)
- The pipeline: recorded session → object detection (7 classes), action recognition (8 tags), audio
  commands (Whisper) → merged into one file, the **ARTS Master JSON** (Ananth) → **the rule engine** →
  a JSON report for the feedback app.
- The engine never looks at video or audio: only the events and what could be observed.
- Show the architecture diagram from [rule_engine_report.md](rule_engine_report.md), section 2.
- Say: "It reads Ananth's master JSON directly (D-137); the engine core never changes for a new input
  format."

## 3. The procedure we assess (2 min)
- Source: the **Ground-Truth Procedure Sequence v1.0** (11 December 2026), from the lecturer's video
  (D-127, D-133). Show the flowchart in [procedure.md](procedure.md).
- What changed with the GT document:
  - "Charging" and "Applying gel" are compulsory: two new rules, A9 and A10 (D-134);
  - the spoken shock command is not part of the procedure: removed (D-135);
  - "chest" is required in "Continue chest compressions" (D-136);
  - the defibrillator's charging sound is added once Sanjeevan's classifier exists; the second
    paddle's firm placement is not a separate step (D-133).
- Medical point: "Please confirm this order clinically; it is the project's reference but not yet
  clinically approved (OQ-062)."

## 4. What is built (2 min)
- **18 rules, all built and tested**, all **pending** your approval (none counts until approved, D-043):
  - video (7): R1 gel twice, R2 paddle order, R8 apical before sternal, R3 firm placement, R4 both
    buttons, R5 shock on the screen, R6 removal after the shock;
  - audio (10): A1 oxygen away, A2 continue, A3 stand clear, A4 stop, A9 charging, A10 applying gel,
    R7/A6 restart (one check, two IDs), A7 command order, A8 pre-shock pause (5 s, approved);
  - S1, the order of the whole procedure.
- Each rule gives Pass (direct or inferred), Fail with a named mistake, Unable to Verify, or "Not
  evaluable because of X". Any mistake fails the procedure; there are no severity levels (D-001).

## 5. The design principles (4 min; the key slide for the medical supervisor)
Say each with its example.
1. **Missing data never fails a learner.** A step fails as missing only if it could have been seen or
   heard. *Example: no "stand clear" heard, but the audio wasn't clear → Unable to Verify.*
2. **A "wrong place" Fail needs the right place clearly observed (D-128).** *Example: stand clear heard
   only after the shock fails only if the audio was clear before it.*
3. **A Pass that rests on something NOT happening needs it clearly observed (D-130, D-132).** *Example:
   R6's Pass also says "not removed before the shock", so the zones must have been in view.*
4. **A tag that contradicts the shock on the screen is not a Fail (D-129).** *Example: paddles tagged
   firmly placed only after the shock → Unable to Verify, "contradictory".*
5. **One mistake, one rule (D-119, D-123, D-131).** *Example: gel applied after the placement fails R1
   only, not also the order rule.*
6. **The shock time comes only from the screen (D-093, D-115).** A paddle removal is never evidence of
   a shock.
7. **Clinical values are never invented (D-005, D-062, D-103).** Until you give a time limit, timing
   is "not checked" and the overall result can't be Pass; "no limit" is a valid answer.
8. **An uncertain result never becomes a Pass.**

## 6. Testing (2 min)
- **954 automated tests, all passing** (1 skipped: a charging-sound package test run by CI).
- **19 combined audio + video scenarios** check that every mistake is reported by exactly one rule.
- **Synthetic timelines only:** no participant data, nothing tuned on any dataset.
- **Not yet tested:** real model output end to end; a learner who takes the sternal paddle first;
  agreement with human evaluators (the next step).

## 7. Live demo (3 min)
Run from the repository root:
```powershell
.venv\Scripts\python -m rules.demo --scenario lecturer_audio_video
.venv\Scripts\python -m rules.demo --scenario stand_clear_out_of_order
.venv\Scripts\python -m rules.demo --scenario restart_near_the_shock
```
- Scenario 7: a correct procedure, audio and video together: every built rule passes; the overall
  result is Incomplete only because time limits aren't set yet.
- Scenario 8: "stand clear" said after the buttons: one mistake, one rule (A7).
- Scenario 9: "resume compressions" said right at the shock: Unable to Verify, and the reason names
  the cause (the detector merges continue/resume/start and gives no word times).
- Every demo report says DEMO ONLY: the rules are not approved (D-114).

## 8. Current limits and what we need from the team (2 min)
- **Visibility is missing from the model output.** The master JSON says where a model ran, not when the
  zones, paddles and screen were in view, or when the audio was clear. Without it, steps whose result
  depends on something *not* happening (R1, R2, R6, R8) give Unable to Verify (OQ-079).
- **R8 needs per-paddle placements** (apical and sternal), from Ananth or derived from his boxes (OQ-004).
- **Audio:** a separate start command and word times; the stop, "charging" and "applying gel"
  commands; the GT wording with "chest"; a confidence per command (OQ-009, OQ-080).

## 9. Questions for the medical supervisor (the main ask)
1. **Approve the rule definitions**, one by one (all 18 are pending).
2. **When steps can't be verified (OQ-002):** is the overall result Fail, or "faculty review"?
3. **Time limits (OQ-016):** gel period, shock → removal, shock → restart, stop → shock, oxygen away and
   stand clear before the shock. "No limit" is acceptable.
4. **The pre-shock pause, A8 (OQ-076):** stop → start, or stop → shock? Show the table: on a
   lecturer-like timeline stop → start is 6–8 s (Fail against 5 s), stop → shock 3–4 s (Pass).
5. **Confirm the GT-based decisions:** "charging" and "applying gel" compulsory (D-134), no shock command
   (D-135), "chest" required (D-136).
6. **The order (OQ-062, OQ-077, OQ-063):** confirm it clinically; must oxygen away, stand clear and
   continue be in exactly this order; may any steps swap?
7. **The charging sound (OQ-074):** does it count as evidence for charging?
8. **Both paddles placed together (OQ-059):** one mistake or two (it fails R2 and R8)?
9. **Inference (OQ-061):** may the shock on the screen infer the firm placement and the button press
   when that area was in view but the step wasn't seen?
10. **The chest regions (OQ-012):** to judge "paddle outside its zone".
11. **Repeats (OQ-021 to OQ-023):** gel more than twice, paddles lifted and replaced, buttons pressed
    twice: mistakes or not?
12. **The shock time only from the screen (OQ-057):** acceptable?
13. **The evaluator checklist (OQ-036, OQ-064):** its format, and whether the procedure order (S1) is
    its own item.

## 10. Questions for the computer engineering supervisor
1. **AI use:** does AI-drafted code that I directed, reviewed and corrected fall within AIAS Level 3?
   (Every step is logged in [ai_usage_log.md](ai_usage_log.md).)
2. **Evaluation plan:** comparing the engine with human evaluators: which recordings, which metrics
   (agreement per rule and overall), how many?
3. **Unknown coverage (OQ-001):** keep "Unable to Verify" as the default? (Fail would penalise camera gaps.)
4. **Engineering placeholders (OQ-018):** how to tune the windows and thresholds without overfitting to
   our small dataset?
5. **Division of work (OQ-004, OQ-079):** should visibility and per-paddle placements come from the video
   pipeline, or should the rule engine derive them from the boxes?
6. **Thesis scope:** confirm what counts as my contribution.

## 11. Next steps (1 min)
1. Your answers, then approving the rules one by one.
2. The upstream inputs: visibility, per-paddle placements, the missing audio commands.
3. The evaluator checklist output and the feedback handover.
4. Evaluation against human evaluators on real recordings.

---

**Backup material if asked:** every open question in one table
([open_questions_summary.md](open_questions_summary.md)); the full work report
([rule_engine_report.md](rule_engine_report.md)); the briefing for the medical supervisor
([supervisor_briefing.md](supervisor_briefing.md)).
