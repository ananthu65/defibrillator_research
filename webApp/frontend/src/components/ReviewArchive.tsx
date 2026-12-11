import { useEffect, useState } from "react";

import { ReviewResults, type RunInfo, type SavedReview } from "./ReviewResults";

const endpoint = "/api/saved-reviews";
const date = new Intl.DateTimeFormat("en-LK", { dateStyle: "short", timeStyle: "short", timeZone: "Asia/Colombo" });
type Cutoffs = { video: string; audio: string };
type ReviewView = "reference" | "standard" | "demo";
const viewRoutes: Record<ReviewView, string> = { standard: "", demo: "/presentation", reference: "/reference" };

function initialView(): ReviewView {
  const view = new URLSearchParams(window.location.search).get("view");
  return view === "demo" || view === "standard" ? view : "reference";
}

async function getSaved<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal });
  if (!response.ok) throw new Error("Could not read the saved Ada review.");
  return response.json();
}

export function ReviewArchive({ latestId }: { latestId?: string }) {
  const [runs, setRuns] = useState<RunInfo[]>([]);
  const [selected, setSelected] = useState("");
  const [view, setView] = useState(initialView);
  const [cutoffs, setCutoffs] = useState<Cutoffs>();
  const [loaded, setLoaded] = useState<{ run: SavedReview; view: ReviewView; cutoffs?: Cutoffs }>();
  const [listError, setListError] = useState("");
  const [detailError, setDetailError] = useState("");
  const id = selected || runs[0]?.id;
  const detail = loaded?.run;
  const adjustable = view !== "standard";
  const loadedView = detail?.id === id && loaded?.view === view;
  const matchesView = loadedView && loaded?.cutoffs === cutoffs;

  useEffect(() => {
    const controller = new AbortController();
    if (latestId) {
      setSelected("");
      setCutoffs(undefined);
    }
    setListError("");
    void getSaved<RunInfo[]>(endpoint, controller.signal).then((result) => {
      if (!controller.signal.aborted) setRuns(result);
    }).catch(() => {
      if (!controller.signal.aborted) setListError("Could not load completed reviews.");
    });
    return () => controller.abort();
  }, [latestId]);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();
    setDetailError("");
    const query = cutoffs ? `?${new URLSearchParams(cutoffs)}` : "";
    void getSaved<SavedReview>(`${endpoint}/${id}${viewRoutes[view]}${query}`, controller.signal).then((result) => {
      if (!controller.signal.aborted) setLoaded({ run: result, view, cutoffs });
    }).catch(() => {
      if (!controller.signal.aborted) setDetailError("Could not load the selected report for this review.");
    });
    return () => controller.abort();
  }, [id, view, cutoffs]);

  return (
    <>
      {listError && <p role="alert" className="ada-connection__error">{listError}</p>}
      {runs.length > 0 && (
        <div className="model-select">
          <label className="model-select__label" htmlFor="saved-review">Completed runs</label>
          <select id="saved-review" className="model-select__control" value={selected} onChange={(event) => {
            setSelected(event.target.value);
            setCutoffs(undefined);
          }}>
            <option value="">Latest run</option>
            {runs.map((run) => (
              <option key={run.id} value={run.id}>
                {date.format(new Date(run.completed_at))} · {run.models.detector} · {run.models.action} · Whisper {run.models.audio} · {run.id.slice(0, 8)}
              </option>
            ))}
          </select>
        </div>
      )}
      {id && (
        <div className="model-select">
          <label className="model-select__label" htmlFor="review-mode">Report view</label>
          <select id="review-mode" className="model-select__control" value={view}
            onChange={(event) => {
              setView(event.target.value as ReviewView);
              setCutoffs(undefined);
            }}>
            <option value="reference">GT reference sequence</option>
            <option value="standard">Standard review</option>
            <option value="demo">Presentation demo</option>
          </select>
        </div>
      )}
      {adjustable && loadedView && detail?.engine_settings && (
        <details className="demo-cutoffs" key={`${id}/${view}`}>
          <summary>Adjust confidence thresholds</summary>
          <form onSubmit={(event) => {
            event.preventDefault();
            const fields = new FormData(event.currentTarget);
            setCutoffs({ video: String(Number(fields.get("video"))), audio: String(Number(fields.get("audio"))) });
          }}>
            <div className="confidence-fields">
              <label>Minimum video confidence (%) <input name="video" type="number" required min={0} max={100} step={0.01}
                defaultValue={Number((detail.engine_settings.confidence_thresholds.video.value * 100).toFixed(2))} /></label>
              <label>Minimum audio confidence (%) <input name="audio" type="number" required min={0} max={100} step={0.01}
                defaultValue={Number((detail.engine_settings.confidence_thresholds.audio.value * 100).toFixed(2))} /></label>
            </div>
            <button className="filled-button" type="submit" disabled={!matchesView && !detailError}>Recheck steps</button>
          </form>
        </details>
      )}
      {detailError && <p role="alert" className="ada-connection__error">{detailError}</p>}
      {id && !matchesView && !detailError && <p role="status" className="review-setup__description">
        {adjustable ? "Checking steps…" : "Reading saved evidence…"}
      </p>}
      {detail && matchesView && <ReviewResults run={detail} />}
    </>
  );
}
