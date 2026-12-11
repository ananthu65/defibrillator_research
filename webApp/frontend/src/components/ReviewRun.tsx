import { useEffect, useState } from "react";

import { ModelSelect, type ModelOption } from "./ModelSelect";
import { ReviewArchive } from "./ReviewArchive";
import type { ModelChoices, RunModels } from "./ReviewResults";

type ReviewJob = {
  id?: string;
  phase: "idle" | "uploading" | "running" | "done" | "failed";
  message?: string;
  models?: RunModels;
  elapsed_seconds?: number;
  transfer?: { sent_bytes: number; total_bytes: number | null; elapsed_seconds: number } | null;
};

type ModelGroup = keyof ModelChoices;
type ModelCatalog = {
  connected: boolean;
  options: Record<ModelGroup, (ModelOption & { available: boolean })[]>;
};

const modelLabels: Record<ModelGroup, string> = {
  detector: "Object detector",
  action: "Action spotter",
  audio: "Audio model",
};
const groups = Object.keys(modelLabels) as ModelGroup[];
const endpoint = "/api/ada/review";

async function requestReview(options?: RequestInit): Promise<ReviewJob> {
  const response = await fetch(endpoint, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "Ada review request failed.");
  return result;
}

function uploadReview(file: File, models: ModelChoices, onProgress: (bytes: number) => void): Promise<ReviewJob> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${endpoint}?${new URLSearchParams(models)}`);
    request.responseType = "json";
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (event) => onProgress(event.loaded);
    request.onerror = () => reject(new Error("The upload connection was interrupted."));
    request.onload = () => {
      if (request.status >= 200 && request.status < 300 && request.response) {
        resolve(request.response);
      } else {
        reject(new Error(request.response?.detail || "Could not start the review."));
      }
    };
    request.send(file);
  });
}

function formatTime(seconds: number) {
  const whole = Math.max(0, Math.ceil(seconds));
  const minutes = Math.floor(whole / 60);
  return minutes ? `${minutes}m ${whole % 60}s` : `${whole}s`;
}

export function ReviewRun({ file }: { file: File | null }) {
  const [job, setJob] = useState<ReviewJob>({ phase: "idle" });
  const [catalog, setCatalog] = useState<ModelCatalog>();
  const [catalogError, setCatalogError] = useState("");
  const [models, setModels] = useState<Partial<ModelChoices>>({});
  const [uploading, setUploading] = useState(false);
  const [previousId, setPreviousId] = useState<string>();
  const [submittedFile, setSubmittedFile] = useState<File>();
  const [browserBytes, setBrowserBytes] = useState(0);
  const [startedAt, setStartedAt] = useState<number>();
  const [now, setNow] = useState(Date.now);
  const [error, setError] = useState("");
  const busy = uploading || job.phase === "uploading" || job.phase === "running";
  const { detector, action, audio } = models;
  const ready = catalog?.connected && groups.every((group) => (
    catalog.options[group].some((option) => option.available && option.value === models[group])
  ));

  useEffect(() => {
    const controller = new AbortController();
    const loadModels = async () => {
      try {
        const response = await fetch("/api/ada/models", { signal: controller.signal });
        if (!response.ok) throw new Error("Could not load Ada model availability. Reopen Review to retry.");
        const result: ModelCatalog = await response.json();
        if (controller.signal.aborted) return;
        setCatalog(result);
        setCatalogError("");
        setModels((current) => ({
          detector: current.detector ?? result.options.detector[0]?.value,
          action: current.action ?? result.options.action[0]?.value,
          audio: current.audio ?? result.options.audio[0]?.value,
        }));
      } catch (failure) {
        if (!controller.signal.aborted) {
          setCatalog(undefined);
          setCatalogError(failure instanceof Error ? failure.message : "Could not load Ada models.");
        }
      }
    };
    const refresh = () => void loadModels();
    refresh();
    window.addEventListener("focus", refresh);
    return () => {
      controller.abort();
      window.removeEventListener("focus", refresh);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    let delay = 3000;
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const current = await requestReview({ signal: controller.signal });
        if (controller.signal.aborted) return;
        const active = current.phase === "uploading" || current.phase === "running";
        if (!uploading || (active && current.id !== previousId)) setJob(current);
        delay = active || uploading ? 2000 : 8000;
      } catch {
        if (controller.signal.aborted) return;
      } finally {
        refreshing = false;
      }
      timer = window.setTimeout(refresh, delay);
    };
    void refresh();
    const refreshOnFocus = () => {
      window.clearTimeout(timer);
      if (!controller.signal.aborted) void refresh();
    };
    window.addEventListener("focus", refreshOnFocus);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.removeEventListener("focus", refreshOnFocus);
    };
  }, [uploading, previousId]);

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  const start = async () => {
    if (!file || busy || !ready || !detector || !action || !audio) return;
    setPreviousId(job.id);
    const started = Date.now();
    setStartedAt(started);
    setNow(started);
    setBrowserBytes(0);
    setUploading(true);
    setJob({ phase: "uploading", message: "Sending the video to Ada." });
    setError("");
    try {
      setJob(await uploadReview(file, { detector, action, audio }, setBrowserBytes));
      setSubmittedFile(file);
    } catch (failure) {
      setJob({ phase: "failed" });
      setError(failure instanceof Error ? failure.message : "Could not start the review.");
    } finally {
      setUploading(false);
    }
  };

  const transferring = job.phase === "uploading";
  const serverTransfer = transferring ? job.transfer : null;
  const total = serverTransfer?.total_bytes ?? (uploading ? file?.size : undefined);
  const sent = serverTransfer?.sent_bytes ?? browserBytes;
  const elapsed = job.elapsed_seconds ?? (startedAt === undefined ? undefined : (now - startedAt) / 1000);
  const transferElapsed = serverTransfer?.elapsed_seconds ?? elapsed;
  const percent = total ? Math.min(100, Math.floor(sent / total * 100)) : undefined;
  const remaining = total && sent > 0 && sent < total && transferElapsed !== undefined && transferElapsed >= 2
    ? (total - sent) * transferElapsed / sent
    : undefined;

  return (
    <section className="review-setup" aria-labelledby="results-title">
      <div>
        <h2 id="results-title" className="section-title">Run assessment</h2>
        {!catalog?.connected && !catalogError && (
          <p className="review-setup__description">{catalog ? "Connect to Ada to check model availability." : "Checking model availability…"}</p>
        )}
        {catalogError && <p role="alert" className="ada-connection__error">{catalogError}</p>}
        {catalog && (
          <div className="review-model-options">
            {groups.map((group) => (
              <ModelSelect key={group} label={modelLabels[group]} value={(busy && job.models?.[group]) || models[group] || ""}
                disabled={busy || !catalog.connected}
                options={catalog.options[group].map(({ value, label, available }) => ({
                  value, label: catalog.connected && !available ? `${label} (unavailable on Ada)` : label,
                  disabled: catalog.connected && !available,
                }))}
                onChange={(value) => setModels((current) => ({ ...current, [group]: value }))}
              />
            ))}
          </div>
        )}
        {catalog?.connected && !ready && <p className="review-setup__description">Select an available model in each list.</p>}
      </div>
      <div>
        <button type="button" className="filled-button" disabled={!file || busy || !ready} onClick={() => void start()}>
          {file && file === submittedFile && !busy ? "Run again on Ada" : "Upload and analyze on Ada"}
        </button>
        <p role="status" className="review-setup__description">{job.message ?? "Choose a video to begin."}</p>
        {transferring && (
          <div className="review-progress">
            <progress aria-label={serverTransfer ? "Upload to Ada" : "Browser upload"} max={100} value={percent} />
            <p className="review-setup__description">
              {serverTransfer ? "Upload to Ada" : "Browser upload"}{percent === undefined ? "" : ` · ${percent}%`}
              {remaining === undefined ? "" : ` · About ${formatTime(remaining)} left`}
            </p>
          </div>
        )}
        {busy && elapsed !== undefined && <p className="review-setup__description">Elapsed · {formatTime(elapsed)}</p>}
        {job.phase === "running" && <p className="review-setup__description">The rules report will appear here when analysis finishes.</p>}
        {error && <p role="alert" className="ada-connection__error">{error}</p>}
      </div>
      <ReviewArchive latestId={job.phase === "done" ? job.id : undefined} />
    </section>
  );
}
