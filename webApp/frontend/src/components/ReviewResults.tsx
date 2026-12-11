import { useRef } from "react";

import { ConfidenceEditor } from "./ConfidenceEditor";

type RuleResult = {
  rule_id: string;
  title: string;
  kind: string;
  evaluated: boolean;
  reason: string;
  evidence: string[];
  flags: string[];
  timestamps: Record<string, number | null>;
  order?: string;
};

export type TimelineEvent = {
  event_id: string;
  event_name: string;
  source: string;
  start: number;
  end: number;
  confidence: number | null;
};

export type ReviewReport = {
  report_version: number;
  kind?: string;
  demo_notice: string | null;
  overall: { result: string; summary: string; flags: string[] };
  rules: RuleResult[];
  timeline: {
    anomalies: { code: string; message: string }[];
    events: TimelineEvent[];
    excluded: (TimelineEvent & { threshold: number })[];
    unresolved_labels: { event_id: string; label: string }[];
  };
};

export type ModelChoices = { detector: string; action: string; audio: string };
export type RunModels = ModelChoices & { action_backbone: string };
export type EvidenceCounts = { video_candidates: number; audio_candidates: number };
type VisualCandidate = TimelineEvent & {
  metadata: { frame_index: number; min_paddle_overlap?: number; min_normalized_gap?: number; supporting_detection_ids: string[] };
};
type VisualEvidence = {
  candidates: VisualCandidate[];
  ambiguous_frames_by_class: Record<string, number>;
  duplicates_collapsed_for_geometry: Record<string, number>;
  placement_metrics: Record<string, { zone_box_frames: number; paired_frames: number; inside_frames: number; peak_overlap: number | null }>;
  visibility: Record<string, { intervals_s: [number, number][]; coverage: string; source: string | null }>;
};

export type RunInfo = {
  id: string;
  completed_at: string;
  audio: string;
  models: RunModels;
  evidence?: EvidenceCounts;
  demo_available: boolean;
};

type DetectedObject = { label: string; detections: number; peak_score: number; peak_time: number };
export type SavedReview = RunInfo & {
  report: ReviewReport;
  events: TimelineEvent[];
  unmapped_actions: TimelineEvent[];
  reference_candidates?: TimelineEvent[];
  objects: { frames: number; classes: DetectedObject[] };
  object_candidate_floor?: number;
  action_candidate_floor?: number;
  visual_evidence?: VisualEvidence;
  engine_settings?: {
    source: "applied" | "reproduced" | "demo" | "reference";
    confidence_thresholds: Record<string, { value: number; placeholder: boolean }>;
  } | null;
};

const labels: Record<string, string> = {
  pass_direct: "Pass",
  pass_inferred: "Pass (inferred)",
  fail: "Fail",
  unable_to_verify: "Unable to Verify",
  not_evaluable: "Not Evaluable",
  pending: "Pending",
  assumed: "Assumed",
  engine_error: "Engine Error",
};

const yoloName = (value: string) => value.replace(/^yolo/, "YOLO");
const label = (value: string) => value.replaceAll("_", " ");
const time = (seconds: number) => `${seconds.toFixed(2)} s`;
const score = (value: number | null) => value === null ? "Unavailable" : `${(value * 100).toFixed(1)}%`;
const span = (event: TimelineEvent) =>
  event.start === event.end ? time(event.start) : `${time(event.start)} – ${time(event.end)}`;
const reportTime = new Intl.DateTimeFormat("en-LK", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Colombo" });
const didPass = (kind: string) => kind === "pass_direct" || kind === "pass_inferred";
const tone = (kind: string) => didPass(kind) ? "pass" : kind === "fail" ? "fail" :
  kind === "pending" ? "pending" : "review";

function downloadFile(content: string, type: string, filename: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ReviewResults({ run }: { run: SavedReview }) {
  const printable = useRef<HTMLDivElement>(null);
  const { id, report, models, audio, events, unmapped_actions: unmapped, objects } = run;
  const presentation = Boolean(report.demo_notice);
  const reference = report.kind === "reference_sequence_report";
  const passed = report.rules.filter((rule) => didPass(rule.kind)).length;
  const evaluated = report.rules.filter((rule) => rule.evaluated).length;
  const pendingReasons = Array.from(new Set(report.rules.filter((rule) => rule.kind === "pending").map((rule) => rule.reason)));
  const totals = [
    { title: "Passed", count: passed, tone: "pass" },
    { title: "Failed", count: report.rules.filter((rule) => rule.kind === "fail").length, tone: "fail" },
    { title: "Unable to Verify", count: report.rules.filter((rule) => rule.kind === "unable_to_verify").length, tone: "review" },
    ...["not_evaluable", "pending", "assumed", "engine_error"].map((kind) => ({
      title: labels[kind], count: report.rules.filter((rule) => rule.kind === kind).length, tone: tone(kind),
    })).filter(({ count }) => count > 0),
  ];
  const geometry = run.visual_evidence;
  const derived = geometry?.candidates ?? [];
  const derivedIds = new Set(derived.map((event) => event.event_id));
  const evidenceById = new Map([...events, ...derived, ...report.timeline.excluded, ...report.timeline.events]
    .map((event) => [event.event_id, event]));
  const excluded = new Set(report.timeline.excluded.map((event) => event.event_id));
  const kept = new Set(report.timeline.events.map((event) => event.event_id));
  const unresolved = new Set(report.timeline.unresolved_labels.map((issue) => issue.event_id));
  const retainedUnresolved = report.timeline.events.filter((event) => unresolved.has(event.event_id)).length;
  const displayedEvents = [...events, ...(reference ? run.reference_candidates ?? [] : unmapped)]
    .sort((first, second) => first.start - second.start);
  const unmappedIds = new Set(reference ? [] : unmapped.map((event) => event.event_id));
  const settings = run.engine_settings?.confidence_thresholds;
  const variant = presentation && settings
    ? `-${reference ? "reference" : "presentation"}-v${(settings.video.value * 100).toFixed(2)}-a${(settings.audio.value * 100).toFixed(2)}`
    : "";
  const thresholds = ["video", "audio"].map((source) => {
    const recorded = Array.from(new Set(report.timeline.excluded
      .filter((event) => event.source === source).map((event) => event.threshold)));
    const setting = run.engine_settings?.confidence_thresholds[source];
    const values = recorded.length ? recorded : setting ? [setting.value] : [];
    const provenance = run.engine_settings?.source === "reference" ? "Applied in this reference review"
      : run.engine_settings?.source === "demo" ? "Applied in this demo" : run.engine_settings?.source === "applied"
      ? "Saved with this run" : recorded.length
        ? "Recorded in excluded events" : setting
          ? "Reproduced with current configuration" : "No cutoff saved for this source";
    return { source, value: values.length ? values.map(score).join(", ") : "Unavailable",
      provenance: setting?.placeholder ? `${provenance} · engineering placeholder` : provenance };
  });

  function downloadReport() {
    if (!printable.current) return;
    const reportContents = printable.current.cloneNode(true) as HTMLDivElement;
    reportContents.querySelectorAll("details").forEach((section) => { section.open = true; });
    const page = `<!DOCTYPE html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>ARTS review report</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;margin:32px auto;max-width:1020px;padding:0 16px;color:#23232a}
table{border-collapse:collapse;width:100%;margin:12px 0 20px}
th,td{padding:6px 10px;text-align:left;border-bottom:1px solid #ccc;vertical-align:top}
li{margin-bottom:5px} h2,h3,h4{margin:24px 0 4px} p{margin:6px 0}
.engine-result{text-transform:capitalize}
.presentation-notice{border:2px solid #9a3e20;color:#7d2e16;padding:8px 12px}
.rule-marker{display:inline-flex;align-items:center;justify-content:center;width:1.2em;height:1.2em;border:1px solid currentColor;border-radius:3px;margin-right:.45em}
.rule-marker--pass{color:#216141}.rule-marker--fail{color:#a52b22}
.assessment-steps{padding:0;list-style:none}.assessment-step{border-bottom:1px solid #ccc;padding:8px 0}
.step-summary{display:flex;align-items:center;gap:8px}.step-badge{margin-left:auto;font-weight:600}
.step-qualifiers{display:block;font-size:.85em}.outcome-counts{display:flex;flex-wrap:wrap;gap:18px;padding:0;list-style:none}
@media print{tr,.assessment-step{break-inside:avoid}body{margin:0;max-width:none}}
</style><body>${reportContents.outerHTML}</body></html>`;
    downloadFile(page, "text/html;charset=utf-8", `arts-review-${id}${variant}.html`);
  }

  return (
    <div className="review-results">
      <div className="review-results" ref={printable}>
        <div>
          <h3 className="section-title">{reference ? "GT reference sequence" : presentation ? "Presentation demo" : "Completed review"}</h3>
          {report.demo_notice && <p className="presentation-notice"><strong>{report.demo_notice}</strong></p>}
          <p className="review-setup__description">
            ARTS development report · {reportTime.format(new Date(run.completed_at))} · Run {id.slice(0, 8)}
          </p>
        </div>
        <section aria-labelledby="step-results">
          <h4 id="step-results" className="section-title">Step results</h4>
          <p className="review-overall"><strong>Overall</strong> · <span className="engine-result">{label(report.overall.result)}</span></p>
          {reference && <p className="review-setup__description">
            A tick marks an observed or inferred step. Open each step for its evidence and order check.
          </p>}
          <ul className="outcome-counts" aria-label="Outcome totals">
            {totals.map(({ title, count, tone }) => (
              <li key={title} className={`outcome-count outcome--${tone}`}><strong>{count}</strong> {title}</li>
            ))}
          </ul>
          {pendingReasons.length === 1 && <p className="review-setup__description">{pendingReasons[0]}.</p>}
          <ul className="assessment-steps">
            {report.rules.map((rule) => {
              const qualifiers = [
                rule.order === "reversed" && "Out of order",
                rule.flags.includes("order_not_checked") && "Order unverified",
                rule.flags.includes("order_partially_checked") && "Order partially checked",
                rule.flags.includes("timing_not_checked") && "Timing unchecked",
                rule.flags.includes("wording_not_checked") && "Exact wording unverified",
                rule.evidence.some((id) => derivedIds.has(id)) && "Uses experimental geometry",
              ].filter(Boolean);
              return (
                <li key={rule.rule_id} className="assessment-step">
                  <details>
                    <summary className="step-summary">
                      <span aria-hidden="true" className={`rule-marker${didPass(rule.kind) ? " rule-marker--pass" : rule.kind === "fail" ? " rule-marker--fail" : ""}`}>
                        {didPass(rule.kind) ? "✓" : rule.kind === "fail" ? "×" : ""}
                      </span>
                      <span className="step-title">
                        <strong>{rule.title ? `${rule.rule_id} · ${rule.title}` : rule.rule_id}</strong>
                        {qualifiers.length > 0 && <span className="step-qualifiers">{qualifiers.join(" · ")}</span>}
                      </span>
                      <span className={`step-badge outcome--${tone(rule.kind)}`}>{labels[rule.kind] ?? rule.kind}</span>
                    </summary>
                    <div className="step-reason">
                      <p className="review-setup__description">{rule.rule_id} · {rule.reason}</p>
                      {Object.values(rule.timestamps).some((value) => value !== null) && (
                        <p className="review-setup__description">
                          {Object.entries(rule.timestamps)
                            .flatMap(([name, value]) => value === null ? [] : [`${label(name)} ${time(value)}`]).join(" · ")}
                        </p>
                      )}
                      {rule.evidence.length > 0 && (
                        <ul className="review-model-summary">
                          {rule.evidence.map((eventId) => {
                            const event = evidenceById.get(eventId);
                            return <li key={eventId}>{event
                              ? `${span(event)} · ${event.source} · ${label(event.event_name)} · ${score(event.confidence)}`
                              : `Evidence record ${eventId}`}</li>;
                          })}
                        </ul>
                      )}
                    </div>
                  </details>
                </li>
              );
            })}
          </ul>
        </section>
        <details className="review-diagnostics">
          <summary>Model and evidence details</summary>
          <div className="review-results">
            {presentation && geometry && (
              <details>
                <summary>Placement, gel and zone visibility evidence</summary>
                <p className="review-setup__description">Geometry candidates are experimental. Zone visibility comes from reviewed intervals.</p>
                <ul className="review-model-summary">
                  {Object.entries(geometry.visibility).map(([scope, { intervals_s, source }]) => (
                    <li key={scope}>{label(scope.replace("region:", ""))} · {source && intervals_s.length
                      ? `${intervals_s.map(([start, end]) => `${time(start)} to ${time(end)}`).join(", ")} (${label(source)})`
                      : "Unknown visibility"}</li>
                  ))}
                  {Object.values(geometry.duplicates_collapsed_for_geometry).some(Boolean) && (
                    <li>{Object.entries(geometry.duplicates_collapsed_for_geometry)
                      .map(([name, count]) => `${count} duplicate ${label(name)} detections consolidated for geometry`).join(" · ")}</li>
                  )}
                  {Object.entries(geometry.placement_metrics).map(([name, metrics]) => (
                    <li key={name}>{name} · {metrics.zone_box_frames} frames with a zone box · {metrics.paired_frames} paired frames
                      {" · "}{metrics.inside_frames} qualifying overlap frames · peak overlap {score(metrics.peak_overlap)}</li>
                  ))}
                </ul>
                {derived.length ? (
                  <div className="evidence-table">
                    <table>
                      <thead><tr><th scope="col">Candidate</th><th scope="col">Time</th><th scope="col">Frame</th>
                        <th scope="col">Geometry</th><th scope="col">Score</th><th scope="col">Timeline</th></tr></thead>
                      <tbody>{derived.map((event) => (
                        <tr key={event.event_id}>
                          <td>{label(event.event_name)}</td><td>{span(event)}</td><td>{event.metadata.frame_index}</td>
                          <td>{event.metadata.min_paddle_overlap !== undefined
                            ? `${score(event.metadata.min_paddle_overlap)} inside zone`
                            : `Gap ${score(event.metadata.min_normalized_gap ?? null)} of frame diagonal`}</td>
                          <td>{score(event.confidence)}</td>
                          <td>{kept.has(event.event_id) ? "Retained" : excluded.has(event.event_id) ? "Excluded" : "Not retained"}</td>
                        </tr>
                      ))}</tbody>
                    </table>
                  </div>
                ) : <p className="review-setup__description">No supported placement or gel candidates were derived.</p>}
              </details>
            )}
            <div className="engine-overview">
              <h4 className="section-title">Rule engine output</h4>
              <p><strong>Overall result</strong> · <span className="engine-result">{label(report.overall.result)}</span></p>
              <p><strong>Rules evaluated</strong> · {evaluated} of {report.rules.length}</p>
              <p><strong>Timeline preparation</strong> · {kept.size} retained · {excluded.size} excluded
                {retainedUnresolved > 0 && ` · ${retainedUnresolved} retained with unresolved labels`}</p>
              <details>
                <summary>Engine summary and flags</summary>
                <p>{report.overall.summary}</p>
                {report.overall.flags.length > 0 && <p>{report.overall.flags.map(label).join(" · ")}</p>}
              </details>
            </div>
            <div>
              <h4 className="section-title">Models used</h4>
              <ul className="review-model-summary">
                <li><strong>Object detection</strong> · {yoloName(models.detector)}</li>
                <li><strong>Action spotting</strong> · {models.action} ({yoloName(models.action_backbone)} features)</li>
                <li><strong>Audio</strong> · Whisper {models.audio} + prompt2 / Silero vadD{audio === "complete" ? " · Complete" : " · Unavailable"}</li>
              </ul>
              {audio !== "complete" && <p className="review-setup__description">{audio}</p>}
            </div>
            <div>
              <h4 className="section-title">Confidence cutoffs</h4>
              <div className="evidence-table">
                <table>
                  <thead><tr><th scope="col">Stage</th><th scope="col">Minimum score</th><th scope="col">Source</th></tr></thead>
                  <tbody>
                    <tr><td>Object detector export</td>
                      <td>{score(run.object_candidate_floor ?? null)}</td>
                      <td>{run.object_candidate_floor === undefined ? "No cutoff saved with this run" : "Saved model setting"}</td>
                    </tr>
                    {run.action_candidate_floor !== undefined && (
                      <tr><td>Action spotter export</td><td>{score(run.action_candidate_floor)}</td><td>Saved model setting</td></tr>
                    )}
                    {thresholds.map(({ source, value, provenance }) => (
                      <tr key={source}><td>Rule engine · {source} evidence</td><td>{value}</td><td>{provenance}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            {report.timeline.anomalies.length > 0 && (
              <div>
                <h4 className="section-title">Timeline needs review</h4>
                <ul className="review-model-summary">
                  {report.timeline.anomalies.map(({ code, message }, index) => (
                    <li key={`${code}-${index}`}>{label(message)}</li>
                  ))}
                </ul>
              </div>
            )}
            <details>
              <summary>Model predictions · video actions and audio commands ({displayedEvents.length})</summary>
              <p className="review-setup__description">Scores are model outputs. The timeline column shows how each candidate reached the rules engine.</p>
              <div className="evidence-table">
                <table>
                  <thead><tr><th scope="col">Time</th><th scope="col">Source</th><th scope="col">Candidate</th>
                    <th scope="col">Confidence</th><th scope="col">Timeline</th></tr></thead>
                  <tbody>
                    {displayedEvents.map((event) => (
                      <tr key={event.event_id}><td>{span(event)}</td><td>{event.source}</td>
                        <td>{label(event.event_name)}</td><td>{score(event.confidence)}</td>
                        <td>{unmappedIds.has(event.event_id) ? "Not mapped" : excluded.has(event.event_id) ? "Excluded" :
                          unresolved.has(event.event_id) ? "Retained · label unresolved" : kept.has(event.event_id) ? "Retained" : "Not retained"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {displayedEvents.length === 0 && <p>No action or audio candidates in this run.</p>}
              </div>
            </details>
            <details>
              <summary>Object predictions ({objects.classes.length} classes)</summary>
              <p className="review-setup__description">
                {objects.frames} frames read. Box counts include repeated detections across frames.
              </p>
              <div className="evidence-table">
                <table>
                  <thead><tr><th scope="col">Object</th><th scope="col">Boxes</th><th scope="col">Peak confidence</th>
                    <th scope="col">Time of peak</th></tr></thead>
                  <tbody>
                    {objects.classes.map((object) => (
                      <tr key={object.label}><td>{label(object.label)}</td><td>{object.detections}</td>
                        <td>{score(object.peak_score)}</td><td>{time(object.peak_time)}</td></tr>
                    ))}
                  </tbody>
                </table>
                {objects.classes.length === 0 && <p>No object boxes in this run.</p>}
              </div>
            </details>
          </div>
        </details>
      </div>
      {!presentation && <ConfidenceEditor key={`${models.action}/${models.action_backbone}/${models.audio}`}
        candidates={displayedEvents} models={models} />}
      <div><button type="button" className="outline-button" onClick={downloadReport}>Download HTML report</button></div>
    </div>
  );
}
