import { useState } from "react";

import type { RunModels, TimelineEvent } from "./ReviewResults";

type Source = "video" | "audio";
type Thresholds = { minimum: number; overrides: Record<string, number> };
type Preferences = Record<Source, Thresholds>;

const sources = ["video", "audio"] as const;
const sourceLabels = { video: "Video action", audio: "Audio command" };
const defaultThresholds: Thresholds = { minimum: 0, overrides: {} };
const eventName = (candidate: TimelineEvent) => candidate.event_name.replaceAll("_", " ");

function readThresholds(key: string): Thresholds {
  try {
    const raw = localStorage.getItem(key);
    const saved = raw ? JSON.parse(raw) : null;
    if (typeof saved?.minimum === "number" && saved.overrides && typeof saved.overrides === "object") {
      return saved;
    }
  } catch {
    // Start with all candidates when browser storage is unavailable.
  }
  return defaultThresholds;
}

function validPercent(raw: string) {
  const value = Number(raw);
  return Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0;
}

export function ConfidenceEditor({ candidates, models }: { candidates: TimelineEvent[]; models?: RunModels }) {
  const keys = {
    video: `arts-confidence/video/${models?.action ?? "unknown"}/${models?.action_backbone ?? "unknown"}`,
    audio: `arts-confidence/audio/${models?.audio ?? "unknown"}`,
  };
  const [preferences, setPreferences] = useState<Preferences>(() => ({
    video: readThresholds(keys.video),
    audio: readThresholds(keys.audio),
  }));
  const [selected, setSelected] = useState("");
  const scored = candidates.filter((candidate): candidate is TimelineEvent & { source: Source; confidence: number } =>
    (candidate.source === "video" || candidate.source === "audio") && typeof candidate.confidence === "number"
  );
  const byLabel = new Map(scored.map((candidate) => [`${candidate.source}/${candidate.event_name}`, candidate]));
  const event = byLabel.get(selected);
  const included = scored.filter((candidate) => {
    const { minimum, overrides } = preferences[candidate.source];
    return candidate.confidence >= (overrides[candidate.event_name] ?? minimum) / 100;
  }).sort((first, second) => first.start - second.start);
  const matches = event
    ? included.filter((candidate) => candidate.source === event.source && candidate.event_name === event.event_name)
    : included;

  function update(source: Source, thresholds: Thresholds) {
    setPreferences((current) => ({ ...current, [source]: thresholds }));
    try {
      localStorage.setItem(keys[source], JSON.stringify(thresholds));
    } catch {
      // The preview still works if local storage is disabled.
    }
  }

  return (
    <details className="confidence-editor">
      <summary>Confidence editor</summary>
      <p className="review-setup__description">
        Compare saved candidates with labeled validation recordings. These thresholds are saved in this browser and affect this preview only.
      </p>
      {scored.length === 0 ? <p className="review-setup__description">This review has no scored candidates.</p> : (
        <>
          <div className="confidence-fields">
            {sources.map((source) => (
              <label key={source}>
                <span>{sourceLabels[source]} minimum (%)</span>
                <input type="number" min={0} max={100} step={1} value={preferences[source].minimum}
                  onChange={(change) => update(source, { ...preferences[source], minimum: validPercent(change.target.value) })} />
              </label>
            ))}
            <label>
              <span>Event to inspect</span>
              <select value={event ? selected : ""} onChange={(change) => setSelected(change.target.value)}>
                <option value="">All events</option>
                {Array.from(byLabel, ([key, candidate]) => (
                  <option key={key} value={key}>{eventName(candidate)} ({candidate.source})</option>
                ))}
              </select>
            </label>
            {event && (
              <label>
                <span>Minimum for this event (%)</span>
                <input type="number" min={0} max={100} step={1}
                  placeholder={String(preferences[event.source].minimum)}
                  value={preferences[event.source].overrides[event.event_name] ?? ""}
                  onChange={(change) => {
                    const thresholds = preferences[event.source];
                    const overrides = { ...thresholds.overrides };
                    if (change.target.value === "") delete overrides[event.event_name];
                    else overrides[event.event_name] = validPercent(change.target.value);
                    update(event.source, { ...thresholds, overrides });
                  }} />
              </label>
            )}
          </div>
          <p className="review-setup__description" aria-live="polite">
            {included.length} of {scored.length} candidates meet the preview thresholds.
            {event && ` ${matches.length} match this event.`}
          </p>
          <ul className="review-model-summary confidence-candidates">
            {matches.map((candidate) => (
              <li key={candidate.event_id}>
                {candidate.start.toFixed(2)} s · {eventName(candidate)} · {(candidate.confidence * 100).toFixed(1)}%
              </li>
            ))}
          </ul>
          <button type="button" className="outline-button"
            onClick={() => {
              update("video", defaultThresholds);
              update("audio", defaultThresholds);
            }}>
            Reset thresholds
          </button>
        </>
      )}
    </details>
  );
}
