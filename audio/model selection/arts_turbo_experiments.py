#!/usr/bin/env python3
"""ARTS: improve Whisper turbo on the P files. Turbo only, same 49 files, same scoring.

Runs these settings one by one:
  plain       turbo as before (this time also saves word confidence)
  vad         silence/non-speech removed first (Silero VAD)
  prompt1     the command words are given to Whisper as a hint (my wording)
  prompt2     the hint uses only the wording of the ground-truth script image (not confirmed)
  vad_prompt1, vad_prompt2   VAD and the hint together
Then it builds one report: which setting is better, an extra-words check, a bad-file check
and a charging-tone check.

  python arts_turbo_experiments.py                # run everything
  python arts_turbo_experiments.py --check        # look only, nothing runs
  python arts_turbo_experiments.py --score-only   # rebuild reports from saved results
Needs arts_scoring_v2.py in the same folder.  (pip install silero-vad for the VAD tests)
"""
import argparse, csv, gc, json, sys, time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np
import arts_scoring_v2 as E

MODEL = "turbo"
PROMPT1 = ("Oxygen away. Others away. All stand clear. Continue CPR. Charging. Applying gel. "
           "Stop CPR. Start CPR. Delivering shock.")
# prompt 2: only the wording of the ground-truth script image (not confirmed)
PROMPT2 = ("Free flowing oxygen away. All stand clear. Continue chest compressions. Charging. "
           "Applying gel. Stop. Start.")
EXPERIMENTS = {"plain": dict(vad=False, prompt=None),
               "vad": dict(vad=True, prompt=None),
               "prompt1": dict(vad=False, prompt=PROMPT1),
               "prompt2": dict(vad=False, prompt=PROMPT2),
               "vad_prompt1": dict(vad=True, prompt=PROMPT1),
               "vad_prompt2": dict(vad=True, prompt=PROMPT2)}
VAD = dict(threshold=0.4, min_silence_duration_ms=500, speech_pad_ms=300, min_speech_duration_ms=150)
KEYS = {"gel", "oxygen", "charge", "charging", "stop", "start", "shock", "continue", "away", "cpr",
        "compressions"}

# ------------------------------------------------------------------ running
def vad_clip(wav, vad_model, vad_fn, torch):
    segs = vad_fn(torch.from_numpy(np.asarray(wav, dtype=np.float32)), vad_model, sampling_rate=16000, **VAD)
    if not segs:
        return np.zeros(0, dtype=np.float32)
    gap = np.zeros(int(0.25 * 16000), dtype=np.float32)
    parts = []
    for s in segs:
        parts += [np.asarray(wav[s["start"]:s["end"]], dtype=np.float32), gap]
    return np.concatenate(parts)

def run_experiment(out, name, cfg, files, audio, model, whisper, device, vad):
    d = out / name / "raw"
    d.mkdir(parents=True, exist_ok=True)
    todo = [f for f in files if not (d / f"{f}.json").exists()]
    if not todo:
        print(f"[{name}] all {len(files)} files already done", flush=True)
        return
    print(f"[{name}] running {len(todo)} files", flush=True)
    for f in todo:
        wav = whisper.load_audio(str(audio[f]))
        t0 = time.time()
        clip = wav
        if cfg["vad"]:
            clip = vad_clip(wav, vad[0], vad[1], vad[2])
        if len(clip) < 1600:  # less than 0.1 s of speech found
            text, words = "", []
        else:
            r = model.transcribe(clip, language="en", word_timestamps=True, temperature=0.0,
                                 condition_on_previous_text=False, fp16=device == "cuda",
                                 initial_prompt=cfg["prompt"])
            text = r["text"]
            words = [{"word": w["word"], "start": round(float(w["start"]), 2), "end": round(float(w["end"]), 2),
                      "prob": round(float(w.get("probability", float("nan"))), 3)}
                     for s in r["segments"] for w in s.get("words", [])]
        data = {"proc_s": time.time() - t0, "audio_s": len(wav) / 16000, "kept_s": len(clip) / 16000,
                "text": text, "words": words}
        (d / f"{f}.json").write_text(json.dumps(data, indent=1))
        print(f"[{name}] {f}: {text.strip()[:100]}", flush=True)

# ------------------------------------------------------------------ analysis
def extra_cmd(truth, raw, files, group):
    tot = 0
    for f in files:
        if not f.startswith(group):
            continue
        m = Counter(t for p in truth[f] for t in p["tok"] if t in KEYS)
        w = Counter(t for t in E.norm(raw[f]["text"]) if t in KEYS)
        tot += sum(max(0, w[k] - m[k]) for k in w)
    return tot

def type_wer(res, group):
    rows = [r for r in res["rows"] if r["group"] == group]
    return {t: E.summ([r for r in rows if r["type"] == t]) for t in sorted({r["type"] for r in rows})}

def bad_files(res, raw, files, conf_thr, wer_bad=70.0):
    out = []
    for f in files:
        if not f.startswith("P"):
            continue
        w = raw[f]["words"]
        probs = [x["prob"] for x in w if x.get("prob") is not None and x["prob"] == x["prob"]]
        conf = sum(probs) / len(probs) if probs else 0.0
        starts = Counter(round(x["start"], 2) for x in w)
        loop = bool(starts) and max(starts.values()) > 3
        flag = (not w) or conf < conf_thr or loop
        out.append({"file": f, "WER": res["by_file"][f]["WER"], "conf": round(conf, 3), "words": len(w),
                    "loop": loop, "flag": flag, "bad": res["by_file"][f]["WER"] >= wer_bad})
    return sorted(out, key=lambda r: -r["WER"])

def prominence(x, lo, hi, rlo, rhi, sr=16000, n=4096):
    x = np.asarray(x, dtype=np.float64)
    if len(x) < n:
        x = np.concatenate([x, np.zeros(n - len(x))])
    win, P, c = np.hanning(n), np.zeros(n // 2 + 1), 0
    for i in range(0, len(x) - n + 1, n // 2):
        P += np.abs(np.fft.rfft(x[i:i + n] * win)) ** 2
        c += 1
    P /= max(c, 1)
    f = np.fft.rfftfreq(n, 1 / sr)
    band, ref = (f >= lo) & (f <= hi), (f >= rlo) & (f <= rhi)
    return float(10 * np.log10((P[band].max() + 1e-12) / (np.median(P[ref]) + 1e-12)))

def tone_check(truth, res, files, audio, whisper):
    rows_by = defaultdict(list)
    for r in res["rows"]:
        rows_by[r["file"]].append(r)
    out = []
    for f in files:
        if f not in audio:
            continue
        wav = np.asarray(whisper.load_audio(str(audio[f])), dtype=np.float32)
        for p, r in zip(truth[f], rows_by[f]):
            if p["s"] is None or p["e"] is None:
                continue
            seg = wav[int(max(0, p["s"] - 0.2) * 16000):int((p["e"] + 0.2) * 16000)]
            if len(seg) < 800:
                continue
            out.append({"file": f, "group": r["group"], "type": r["type"], "manual": r["manual"],
                        "start": p["s"], "end": p["e"], "errors": r["errs"], "correct": int(r["errs"] == 0),
                        "tone_dB": round(prominence(seg, 300, 500, 200, 800), 1),
                        "beep_dB": round(prominence(seg, 700, 1400, 500, 2000), 1)})
    return out

def med(v):
    return float(np.median(v)) if v else float("nan")

def f1(x):
    return "-" if x != x else f"{x:.1f}"

# ------------------------------------------------------------------ report
def build_report(out, truth, files, results, raws, warnings, margin, conf_thr, tone, skipped):
    names = [n for n in EXPERIMENTS if n in results]
    base = results.get("plain")
    head = ["setting", "total WER %", "total CER %", "P WER %", "P CER %", "GT WER %", "P phrase correct %",
            "extra command words P", "speed (RTF)", "P WER change vs plain"]
    table, verdicts, good = [], [], []
    for n in names:
        r = results[n]
        ex = extra_cmd(truth, raws[n], files, "P")
        d = (base["P"]["WER"] - r["P"]["WER"]) if base else 0.0
        table.append([n, r["all"]["WER"], r["all"]["CER"], r["P"]["WER"], r["P"]["CER"], r["GT"]["WER"],
                      r["P"]["phrase_correct"], ex, r["rtf"], f"{-d:+.2f}"])
        if n == "plain" or not base:
            continue
        bex = extra_cmd(truth, raws["plain"], files, "P")
        gt_ok = r["GT"]["WER"] <= base["GT"]["WER"] + margin
        ex_ok = ex <= bex * 1.1 + 3
        if d >= margin and gt_ok and ex_ok:
            v = f"{n}: BETTER (P WER down {d:.2f} points, GT and extra words fine)"
            good.append((round(d, 2), -(int(EXPERIMENTS[n]["vad"]) + int(bool(EXPERIMENTS[n]["prompt"]))), n))
        elif d >= margin and not (gt_ok and ex_ok):
            v = (f"{n}: P WER down {d:.2f} points, BUT " + ("GT got worse. " if not gt_ok else "")
                 + ("more extra command words than plain (possible invented commands)." if not ex_ok else ""))
        elif d <= -margin:
            v = f"{n}: WORSE (P WER up {-d:.2f} points)"
        else:
            v = f"{n}: no clear change (P WER {-d:+.2f} points, smaller than the {margin} point margin)"
        verdicts.append(v)
    if not base:
        decision = "The plain run is not finished, so no comparison can be made."
    elif good:
        best = max(good)[2]  # biggest improvement; on a tie the simpler setting
        decision = (f"Best setting: {best} (P WER {results[best]['P']['WER']}% against {base['P']['WER']}% for plain "
                    f"turbo; GT {results[best]['GT']['WER']}% against {base['GT']['WER']}%). Use it for the next steps, "
                    "after checking it against the supervisors' accepted error level.")
    else:
        decision = ("No setting is clearly better than plain turbo. Keep plain turbo; the P-file errors are then "
                    "mostly a recording problem, so use the bad-file flag and Manual Review for those files.")
    types = sorted({t for n in names for t in type_wer(results[n], "P")})
    tw = {n: type_wer(results[n], "P") for n in names}
    bytype = [["phrase type (P files)"] + names] + [
        [t] + [tw[n][t]["WER"] if t in tw[n] else "-" for n in names] for t in types]

    sections = [("Decision", "text", decision + " Margin used: " + str(margin) + " WER points (about "
                 f"{round(margin * 4.86)} words on the P files). With so little data, smaller changes are not reliable.")]
    sections += [("Result for each setting", "table",
                  [["verdict"]] + ([[v] for v in verdicts] if verdicts else [["-"]]), [700])]
    sections += [("All settings (turbo, 49 files)", "table", [head] + table, [60, 60, 60, 55, 55, 55, 70, 75, 55, 80]),
                 ("WER % by phrase type, P files", "table", bytype),
                 ("Settings used", "text",
                  f"plain: turbo, English, temperature 0, no prompt, no VAD. prompt1: the same plus this hint: '{PROMPT1}'. "
                  f"prompt2: the same plus this hint (wording of the ground-truth script, which is not confirmed): '{PROMPT2}'. "
                  "(openai-whisper uses the hint for the first 30 s of each file; nearly all commands are in that time.) "
                  "vad_prompt1 and vad_prompt2 are VAD plus the hint. "
                  f"vad: Silero VAD (threshold {VAD['threshold']}, silence gap {VAD['min_silence_duration_ms']} ms, "
                  f"padding {VAD['speech_pad_ms']} ms) keeps only speech, joined with 0.25 s gaps, then turbo.")]

    # bad files
    if base:
        bf = bad_files(base, raws["plain"], files, conf_thr)
        E.write_csv(out / "bad_files.csv", ["file", "WER_%", "avg_word_confidence", "words", "repeat_loop",
                                            "flagged", "bad_(WER>=70)"],
                    [[b["file"], b["WER"], b["conf"], b["words"], b["loop"], b["flag"], b["bad"]] for b in bf])
        nb, nf = sum(b["bad"] for b in bf), sum(b["flag"] for b in bf)
        hit = sum(b["bad"] and b["flag"] for b in bf)
        mb = med([b["conf"] for b in bf if b["bad"]]); mg = med([b["conf"] for b in bf if not b["bad"]])
        txt = (f"A P file is flagged as Unable to Assess if its average word confidence is below {conf_thr}, or it has "
               f"no words, or a repeat loop (more than 3 words with the same start time). {nb} P files have WER of 70% or "
               f"more; {nf} files are flagged; {hit} of the {nb} bad files are caught. Median confidence: {f1(mb)} for bad "
               f"files, {f1(mg)} for the others. ")
        txt += ("The flag separates bad files well enough to use." if nb and hit / nb >= 0.7 and mb < mg else
                "The flag does not separate the bad files well; do not rely on it yet, and try another threshold with --conf.")
        sections += [("Bad-file check (plain turbo)", "text", txt),
                     ("Per P file, worst first", "table",
                      [["file", "WER %", "avg confidence", "words", "repeat loop", "flagged", "bad"]] +
                      [[b["file"], b["WER"], b["conf"], b["words"], b["loop"], b["flag"], b["bad"]] for b in bf],
                      [80, 70, 90, 60, 80, 70, 60])]
    # tone
    if tone:
        E.write_csv(out / "tone_check.csv", ["file", "group", "type", "manual", "start", "end", "errors", "correct",
                                             "tone_dB", "beep_dB"],
                    [[t[k] for k in ("file", "group", "type", "manual", "start", "end", "errors", "correct",
                                     "tone_dB", "beep_dB")] for t in tone])
        rows = [["phrases (P files)", "correct n", "wrong n", "tone 300-500 Hz: correct", "tone: wrong",
                 "beeps 700-1400 Hz: correct", "beeps: wrong"]]
        verdict = "not enough cases"
        for label, flt in (("applying gel", lambda t: t["type"] == "apply gel"), ("all phrases", lambda t: True)):
            sel = [t for t in tone if t["group"] == "P" and flt(t)]
            c, w = [t for t in sel if t["correct"]], [t for t in sel if not t["correct"]]
            rows.append([label, len(c), len(w), f1(med([t["tone_dB"] for t in c])), f1(med([t["tone_dB"] for t in w])),
                         f1(med([t["beep_dB"] for t in c])), f1(med([t["beep_dB"] for t in w]))])
            if label == "applying gel" and len(c) >= 5 and len(w) >= 5:
                dd = med([t["tone_dB"] for t in w]) - med([t["tone_dB"] for t in c])
                verdict = (f"the tone is {dd:.1f} dB stronger where 'applying gel' fails: the tone probably contributes"
                           if dd >= 3 else f"the tone differs by only {dd:.1f} dB: no clear evidence that the tone causes the gel errors")
        sections += [("Charging-tone check (plain turbo)", "text",
                      "For every typed phrase the audio at its time in your sheet (+-0.2 s) is measured: how much a narrow "
                      "peak stands out above the surrounding sound, in dB (a steady tone gives a high number, speech alone a low "
                      "one). Medians are compared for phrases Whisper got right and wrong. Result for 'applying gel': "
                      + verdict + ". This is indicative only: the sheet times can be off by about 0.5 s and the tone frequency "
                      "(380-420 Hz) is an estimate from a spectrogram."),
                     ("Tone level, correct vs wrong phrases (dB)", "table", rows, [120, 70, 70, 120, 80, 130, 80])]
    sections += [("Sheet warnings", "table", [["warning"]] + [[w] for w in warnings] if warnings else [["warning"], ["none"]], [700]),
                 ("Limits", "text",
                  "651 manual words and 49 files, so small differences are not reliable. All settings use the same files that "
                  "were used to choose turbo, so nothing here is tested on new recordings. The extra-command-word count only "
                  "compares command words Whisper wrote with the words you typed; a student may really say more, so use it "
                  "against the plain run, not as an absolute number.")]
    if skipped:
        sections.append(("Not finished", "text", ", ".join(skipped)))
    E.pdf(out / "report_turbo_experiments.pdf", "Turbo experiments - ARTS LS audio", sections)
    E.write_csv(out / "comparison_experiments.csv", head, table)
    phr = [(r["file"], r["manual"]) for r in results[names[0]]["rows"]]
    cols = {n: results[n]["rows"] for n in names}
    E.write_csv(out / "experiments_transcripts.csv", ["file", "manual_text"] + names,
                [[f, m] + [cols[n][k]["whisper"] + (" *" if cols[n][k]["errs"] else "") for n in names]
                 for k, (f, m) in enumerate(phr)])
    return decision, verdicts

# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", default=str(HERE / "audio_fils"))
    ap.add_argument("--truth", default=str(HERE / "truth.csv"))
    ap.add_argument("--out", default=str(HERE / "turbo_experiments"))
    ap.add_argument("--experiments", nargs="+", default=list(EXPERIMENTS))
    ap.add_argument("--margin", type=float, default=2.0)
    ap.add_argument("--conf", type=float, default=0.5, help="average confidence below this = bad file")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--score-only", action="store_true")
    ap.add_argument("--no-tone", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    exps = [e for e in a.experiments if e in EXPERIMENTS]
    truth, warnings = E.load_truth(a.truth)
    audio = {f.stem.upper(): f for f in sorted(Path(a.audio).rglob("*")) if f.suffix.lower() in E.MEDIA}
    files = [f for f in E.IDS if f in truth and (f in audio or a.score_only or a.check)]
    print("\n".join(warnings))
    print(f"{len(files)} files, {sum(len(truth[f]) for f in files)} phrases, "
          f"{sum(len(p['tok']) for f in files for p in truth[f])} manual words; audio files found: {len(audio)}")
    for n in exps:
        have = sum((out / n / "raw" / f"{f}.json").exists() for f in files)
        print(f"  {n}: {have}/{len(files)} files already done")
    if a.check:
        try:
            import silero_vad  # noqa
            print("silero_vad: installed")
        except ImportError:
            print("silero_vad: NOT installed -> run  pip install silero-vad  (needed for vad and vad_prompt)")
        return

    whisper = None
    try:
        import whisper
    except ImportError:
        if not a.score_only:
            raise
    if not a.score_only:
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print("device:", device, flush=True)
        model, vad = whisper.load_model(MODEL, device=device), None
        for n in exps:
            try:
                if EXPERIMENTS[n]["vad"] and vad is None:
                    from silero_vad import get_speech_timestamps, load_silero_vad
                    vad = (load_silero_vad(), get_speech_timestamps, torch)
                run_experiment(out, n, EXPERIMENTS[n], files, audio, model, whisper, device, vad)
            except Exception as e:  # keep going with the next setting
                print(f"[{n}] FAILED: {e}", flush=True)
            raw = E.load_raw(out, n, files)
            if raw:
                res = E.score_model(n, truth, files, raw)
                (out / n).mkdir(parents=True, exist_ok=True)
                E.total_transcript_csv(out / n, res)
                E.model_report(out / n, res, warnings)
                print(f"[{n}] WER {res['all']['WER']}%  P {res['P']['WER']}%  GT {res['GT']['WER']}%  "
                      f"extra command words (P) {extra_cmd(truth, raw, files, 'P')}", flush=True)

    results, raws, skipped = {}, {}, []
    for n in exps:
        raw = E.load_raw(out, n, files)
        if raw is None:
            skipped.append(n)
            continue
        raws[n], results[n] = raw, E.score_model(n, truth, files, raw)
        if a.score_only:
            (out / n).mkdir(parents=True, exist_ok=True)
            E.total_transcript_csv(out / n, results[n])
            E.model_report(out / n, results[n], warnings)
    if not results:
        print("Nothing finished yet.")
        return
    tone = []
    if "plain" in results and not a.no_tone and whisper is not None and audio:
        print("measuring the charging tone ...", flush=True)
        tone = tone_check(truth, results["plain"], files, audio, whisper)
    decision, verdicts = build_report(out, truth, files, results, raws, warnings, a.margin, a.conf, tone, skipped)
    print("\n" + decision)
    print("\n".join(verdicts))
    print(f"\nDone. Report: {out / 'report_turbo_experiments.pdf'}")
    if skipped:
        print("NOT finished:", " ".join(skipped))

if __name__ == "__main__":
    main()
