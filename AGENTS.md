# Project context for agents

Read `README.md`, `CONTRIBUTING.md`, `docs/team.md`, and `docs/contracts.md`
before changing implementation or shared interfaces.

When present, read these local handover files before continuing work:

1. `ConversationHistory/README.md`
2. `ConversationHistory/CURRENT_STATE.md`
3. `ConversationHistory/DECISIONS.md`
4. The latest dated conversation and work-log entry referenced there.

`ConversationHistory/` is intentionally Git-ignored. It contains the user's
conversation summaries, corrections, plans, and action records. If absent in
another checkout, do not claim to have read it. Continue from available evidence
and request missing context only when necessary for the task.

For video data/training, also read `VideoTrainingdocument/README.md` and its
latest handover. That directory is intentionally ignored too. Preserve historical
records; distinguish planned work, user-reported outcomes, and locally verified
results. Update the local conversation/action records after substantive work.
Do not store passwords, private keys, tokens, or other credentials in the records.

The user's 20 October 2026 clarification: our workstream owns the main pipeline
and video integration; Arnikan owns clinical rules; Sanjeevan owns audio
transcription. Existing rule IDs, rule counts, thresholds, inferred-action
definitions, and diagram examples are provisional unless explicitly agreed.
Do not implement clinical criteria from old documents or example diagrams.
Build generic integration against documented contracts and synthetic fixtures.
