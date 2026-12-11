import { execFile } from "node:child_process";
import { createReadStream } from "node:fs";
import { readFile, readdir, stat } from "node:fs/promises";
import { finished } from "node:stream/promises";
import { createInterface } from "node:readline";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const checkout = fileURLToPath(new URL("../../", import.meta.url));
const reviews = join(checkout, "data/outputs/ada-reviews");
const demoPython = process.env.ARTS_DEMO_PYTHON || (process.platform === "win32"
  ? join(checkout, "data/tools/arts-ada-venv/Scripts/python.exe") : "python3");
const runFile = promisify(execFile);
const jobId = /^[0-9a-f]{32}$/;
// Older action exports store class indices in the frozen ARTS v1 order.
const actionNames = [
  "gel_applied", "first_paddle_taken", "first_paddle_firmly_on_the_chest", "second_paddle_taken",
  "paddles_firmly_on_chest", "both_paddle_buttons_pressed", "shock_delivered_on_screen",
  "paddles_removed_after_shock",
];
const originalModels = { detector: "yolov8m", action: "spot_yolov8m", action_backbone: "yolov8m", audio: "turbo" };
const presentationFile = "report.presentation.json";
const evidenceFiles = new Set(["master_observations.json", "video_objects.json", "video_actions.json",
  "audio_events.json", "timeline.presentation.json", "visual_evidence.json"]);

const jsonFile = async (file) => JSON.parse(await readFile(file, "utf8"));

async function runInfo(id) {
  const folder = join(reviews, id);
  const report = await stat(join(folder, "report.json"));
  const metadata = await jsonFile(join(folder, "model_status.json"));
  const demo_available = await stat(join(folder, presentationFile)).then((file) => file.isFile(), (error) => {
    if (error.code === "ENOENT") return false;
    throw error;
  });
  return { id, completed_at: report.mtime.toISOString(), ...metadata, models: metadata.models ?? originalModels, demo_available };
}

async function listReviews() {
  const entries = await readdir(reviews, { withFileTypes: true }).catch((error) => {
    if (error.code === "ENOENT") return [];
    throw error;
  });
  const results = await Promise.allSettled(entries.filter((entry) => entry.isDirectory() && jobId.test(entry.name))
    .map((entry) => runInfo(entry.name)));
  return results.flatMap((result) => result.status === "fulfilled" ? [result.value] : [])
    .sort((a, b) => b.completed_at.localeCompare(a.completed_at) || a.id.localeCompare(b.id));
}

async function summarizeObjects(file) {
  const input = createReadStream(file, { encoding: "utf8" });
  const lines = createInterface({ input, crlfDelay: Infinity });
  const objects = new Map();
  let frames = 0;
  let checkpoint;
  for await (const line of lines) {
    if (!line.trim()) continue;
    const frame = JSON.parse(line);
    frames++;
    checkpoint ??= frame.checkpoint_sha256;
    for (const box of frame.boxes) {
      const prior = objects.get(box.label);
      if (!prior) {
        objects.set(box.label, { label: box.label, detections: 1, peak_score: box.confidence, peak_time: frame.time_s });
        continue;
      }
      prior.detections++;
      if (box.confidence > prior.peak_score) {
        prior.peak_score = box.confidence;
        prior.peak_time = frame.time_s;
      }
    }
  }
  return { frames, checkpoint, classes: Array.from(objects.values()).sort((a, b) => a.label.localeCompare(b.label)) };
}

function withEvidenceIds(events) {
  // Match the documented file-order IDs from rules.run.load_timeline for pre-engine artifacts.
  const used = new Set(events.map((event) => event.event_id));
  return events.map((event, index) => {
    if (event.event_id != null) return event;
    let id = `event_${String(index + 1).padStart(6, "0")}`;
    while (used.has(id)) id += "_";
    used.add(id);
    return { ...event, event_id: id };
  });
}

async function readPresentation(folder) {
  const content = await readFile(join(folder, presentationFile), "utf8");
  const document = JSON.parse(content);
  if (!document.demo_notice || !document.overall.flags.includes("demo_only")) {
    throw new Error("Presentation reports must carry the rule engine demo notice.");
  }
  return { content, document };
}

function demoOptions(query) {
  const settings = new URLSearchParams(query);
  const args = [];
  for (const name of ["video", "audio"]) {
    const value = settings.get(name);
    if (value === null) continue;
    if (!/^\d{1,3}(?:\.\d{1,2})?$/.test(value) || Number(value) > 100) return null;
    args.push(`--${name}`, String(Number(value) / 100));
  }
  return args;
}

async function runPresentation(id, args) {
  const { stdout } = await runFile(demoPython, ["-m", "webApp.backend.presentation", id, ...args], {
    cwd: checkout, timeout: 15000, maxBuffer: 4 * 1024 * 1024, windowsHide: true,
  });
  return stdout;
}

async function evidenceFor(id, presentationArgs) {
  const folder = join(reviews, id);
  const info = await runInfo(id);
  const [document, timeline, actions, objects] = await Promise.all([
    presentationArgs ? runPresentation(id, presentationArgs).then(JSON.parse) : Promise.all([
      jsonFile(join(folder, "report.json")),
      jsonFile(join(folder, "rule_engine_settings.json")).catch((error) => {
        if (error.code === "ENOENT") return null;
        throw error;
      }),
    ]).then(([report, engine_settings]) => ({ report, engine_settings })),
    jsonFile(join(folder, "timeline.json")),
    jsonFile(join(folder, "action_candidates.json")),
    summarizeObjects(join(folder, "boxes.jsonl")),
  ]);
  const mapped = new Set(timeline.events.filter((event) => event.source === "video")
    .map((event) => JSON.stringify([event.event_name, event.start, event.confidence])));
  const unmapped_actions = actions.predictions.flatMap((prediction) => {
    const name = prediction.label ?? actionNames[prediction.action_id] ?? `Action class ${prediction.action_id}`;
    if (mapped.has(JSON.stringify([name, prediction.time_s, prediction.score]))) return [];
    return [{ event_name: name, source: "video", start: prediction.time_s, end: prediction.time_s,
      confidence: prediction.score, event_id: `spotter-${prediction.action_id}-${prediction.frame_index}` }];
  });
  return { ...info, ...document, events: withEvidenceIds(timeline.events), unmapped_actions, objects,
    spotter_checkpoint: actions.checkpoint_sha256, action_candidate_floor: actions.candidate_floor };
}

export function savedReviews() {
  return {
    name: "arts-saved-reviews",
    configureServer(server) {
      server.middlewares.use("/api/saved-reviews", async (request, response) => {
        if (request.method !== "GET" || request.headers.host !== "127.0.0.1:5173" ||
            request.headers.origin && request.headers.origin !== "http://127.0.0.1:5173" ||
            request.headers["sec-fetch-site"] === "cross-site") {
          response.writeHead(403).end();
          return;
        }
        response.setHeader("Cache-Control", "no-store");
        response.setHeader("X-Content-Type-Options", "nosniff");
        const [path = "", query] = request.url?.split("?", 2) ?? [];
        const match = /^\/([0-9a-f]{32})(?:\/(boxes|engine|presentation|presentation-engine|reference))?$/.exec(path);
        const evidence = /^\/([0-9a-f]{32})\/evidence\/([a-z_.]+)$/.exec(path);
        try {
          if (path === "/" || path === "") {
            response.writeHead(200, { "Content-Type": "application/json" }).end(JSON.stringify(await listReviews()));
          } else if (match && (!match[2] || ["presentation", "reference"].includes(match[2]))) {
            const args = match[2] ? demoOptions(query) : undefined;
            if (args === null) {
              response.writeHead(400).end("Confidence cutoffs must be between 0 and 100.");
              return;
            }
            if (match[2] === "reference") args.push("--reference");
            const body = JSON.stringify(await evidenceFor(match[1], args));
            response.writeHead(200, { "Content-Type": "application/json" }).end(body);
          } else if (evidence && evidenceFiles.has(evidence[2])) {
            const [, id, name] = evidence;
            await runInfo(id);
            const file = join(reviews, id, "review_evidence", name);
            const info = await stat(file).catch((error) => {
              if (error.code === "ENOENT") return null;
              throw error;
            });
            if (!info) await runPresentation(id, ["--prepare"]);
            const { size } = await stat(file);
            response.writeHead(200, {
              "Content-Type": "application/json", "Content-Length": size,
              "Content-Disposition": `attachment; filename="arts-${id}-${name}"`,
            });
            const stream = createReadStream(file);
            response.once("close", () => stream.destroy());
            stream.pipe(response);
            await finished(stream);
          } else if (match?.[2] === "presentation-engine") {
            const id = match[1];
            await runInfo(id);
            const { content } = await readPresentation(join(reviews, id));
            response.writeHead(200, {
              "Content-Type": "application/json",
              "Content-Disposition": `attachment; filename="arts-${id}-presentation-rule-engine.json"`,
            }).end(content);
          } else if (match) {
            const [, id, artifact] = match;
            await runInfo(id);
            const isEngine = artifact === "engine";
            const file = join(reviews, id, isEngine ? "report.json" : "boxes.jsonl");
            const { size } = await stat(file);
            response.writeHead(200, {
              "Content-Type": isEngine ? "application/json" : "application/x-ndjson", "Content-Length": size,
              "Content-Disposition": `attachment; filename="arts-${id}-${isEngine ? "rule-engine.json" : "object-detections.jsonl"}"`,
            });
            const stream = createReadStream(file);
            response.once("close", () => stream.destroy());
            stream.pipe(response);
            await finished(stream);
          } else {
            response.writeHead(404).end();
          }
        } catch (error) {
          if (response.headersSent) {
            response.destroy();
          } else {
            response.writeHead(error.code === "ENOENT" ? 404 : 500).end();
          }
        }
      });
    },
  };
}
