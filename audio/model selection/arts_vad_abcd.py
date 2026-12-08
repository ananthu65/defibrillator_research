#!/usr/bin/env python3
# arts_vad_abcd.py  -  ONE self-contained file (the scoring code and the Whisper-run code are packed inside).
# Upload only this file to ada. It does not need, and does not touch, any other .py file.
import base64, sys, types, zlib
_PACKED = {
    "arts_scoring_v2": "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",
    "arts_turbo_experiments": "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",
}
for _name, _blob in _PACKED.items():
    _m = types.ModuleType(_name)
    _m.__file__ = __file__
    sys.modules[_name] = _m
    exec(compile(zlib.decompress(base64.b64decode(_blob)).decode("utf-8"), _name + ".py", "exec"), _m.__dict__)
del _name, _blob, _m
# ---------------------------------------------------------------- the VAD A-D test itself
"""ARTS: VAD tuning, turbo + prompt2 only. Four VAD settings, same 49 files, same scoring.

  vadA  threshold 0.4, padding 300 ms   (the setting used so far = baseline; run again so the kept times are saved)
  vadB  threshold 0.3                   (catch quieter speech, e.g. "applying gel")
  vadC  padding 500 ms                  (keep more audio around each piece)
  vadD  threshold 0.3 + padding 500 ms  (both)

It also saves which parts of each recording VAD kept, and checks every "applying gel" phrase:
was that time inside a kept part?  (This answers: does VAD cut the phrase out, or does Whisper miss it?)

  python arts_vad_tuning.py --check        # look only
  python arts_vad_tuning.py                # run (about 15-20 min on the GPU)
  python arts_vad_tuning.py --score-only   # rebuild the tables from saved results
Needs arts_scoring_v2.py and arts_turbo_experiments.py in the same folder.
"""
import argparse, csv, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arts_scoring_v2 as E
import arts_turbo_experiments as T

BASE = dict(T.VAD)
VARIANTS = {
    "vadA": dict(BASE),
    "vadB": dict(BASE, threshold=0.3),
    "vadC": dict(BASE, speech_pad_ms=500),
    "vadD": dict(BASE, threshold=0.3, speech_pad_ms=500),
}
for n, p in VARIANTS.items():
    T.EXPERIMENTS[n] = dict(vad=True, prompt=T.PROMPT2, vadp=p)

def covered(ranges, s, e):
    """share of the time span s..e (seconds) that lies inside a kept range"""
    if s is None or e is None or e <= s:
        return None
    tot = sum(max(0.0, min(e, b) - max(s, a)) for a, b in ranges)
    return round(tot / (e - s), 2)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", default=str(HERE / "audio_fils"))
    ap.add_argument("--truth", default=str(HERE / "truth.csv"))
    ap.add_argument("--out", default=str(HERE / "vad_tuning"))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--score-only", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    truth, warnings = E.load_truth(a.truth)
    audio = {f.stem.upper(): f for f in sorted(Path(a.audio).rglob("*")) if f.suffix.lower() in E.MEDIA}
    files = [f for f in E.IDS if f in truth and (f in audio or a.score_only or a.check)]
    print(f"{len(files)} files; audio files found: {len(audio)}")
    for n in VARIANTS:
        have = sum((out / n / "raw" / f"{f}.json").exists() for f in files)
        print(f"  {n} {VARIANTS[n]}: {have}/{len(files)} done")
    if a.check:
        try:
            import silero_vad  # noqa
            print("silero_vad: installed")
        except ImportError:
            print("silero_vad: NOT installed -> pip install silero-vad")
        return
    if not a.score_only:
        import torch, whisper
        from silero_vad import get_speech_timestamps, load_silero_vad
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print("device:", device, flush=True)
        model = whisper.load_model(T.MODEL, device=device)
        vad = (load_silero_vad(), get_speech_timestamps, torch)
        for n in VARIANTS:
            try:
                T.run_experiment(out, n, T.EXPERIMENTS[n], files, audio, model, whisper, device, vad)
            except Exception as e:
                print(f"[{n}] FAILED: {e}", flush=True)

    results, raws = {}, {}
    for n in VARIANTS:
        raw = E.load_raw(out, n, files)
        if raw is None:
            continue
        raws[n], results[n] = raw, E.score_model(n, truth, files, raw)
        (out / n).mkdir(parents=True, exist_ok=True)
        E.total_transcript_csv(out / n, results[n])
        E.model_report(out / n, results[n], warnings)
    if not results:
        print("Nothing finished yet.")
        return

    # 1. summary
    head = ["variant", "total WER %", "total CER %", "P WER %", "GT WER %", "phrases correct %",
            "extra command words P", "audio kept %"]
    rows = []
    for n, r in results.items():
        kept = sum(raws[n][f]["kept_s"] for f in files)
        aud = sum(raws[n][f]["audio_s"] for f in files)
        rows.append([n, r["all"]["WER"], r["all"]["CER"], r["P"]["WER"], r["GT"]["WER"],
                     r["all"]["phrase_correct"], T.extra_cmd(truth, raws[n], files, "P"),
                     round(100 * kept / aud, 1)])
    # 2. "applying gel" check
    gel = []
    for n, r in results.items():
        k = 0
        for f in files:
            frows = [x for x in r["rows"] if x["file"] == f]
            for p, x in zip(truth[f], frows):
                if p["type"] != "apply gel":
                    continue
                rng = raws[n][f].get("kept_ranges")
                cov = covered(rng, p["s"], p["e"]) if rng is not None else None
                gel.append([n, f, p["raw"], x["whisper"], x["errs"], cov])
    with open(out / "vad_tuning_summary.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(head); w.writerows(rows)
    with open(out / "applying_gel_check.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["variant", "file", "sheet phrase", "whisper", "word errors", "share of the phrase time kept by VAD"])
        w.writerows(gel)
    print("\n" + " | ".join(head))
    for r in rows:
        print(" | ".join(str(x) for x in r))
    print("\n'applying gel' phrases (apply-gel type): found / total, and how many were cut by VAD (kept < 50%)")
    for n in results:
        g = [x for x in gel if x[0] == n]
        ok = sum(x[4] == 0 for x in g)
        cut = sum(x[5] is not None and x[5] < 0.5 for x in g)
        wrong_cut = sum(x[4] > 0 and x[5] is not None and x[5] < 0.5 for x in g)
        print(f"  {n}: found {ok}/{len(g)}; VAD kept less than half of {cut}; wrong AND cut by VAD: {wrong_cut}")
    base = results.get("vadA")
    gt_margin, margin = 2.0, 2.0
    good = []
    for n, r in results.items():
        if n == "vadA" or not base:
            continue
        d = base["P"]["WER"] - r["P"]["WER"]
        simp = {"vadB": 1, "vadC": 1, "vadD": 2}.get(n, 0)  # on a tie, fewer changes from the old setting
        if d >= margin and r["GT"]["WER"] <= base["GT"]["WER"] + gt_margin:
            good.append((round(d, 2), -simp, n))
    if not base:
        decision = "vadA (the old setting) is not finished, so no comparison can be made."
    elif good:
        b = max(good)[2]
        decision = (f"Use {b}: P WER {results[b]['P']['WER']}% against {base['P']['WER']}% for vadA "
                    f"(the old setting); GT {results[b]['GT']['WER']}% against {base['GT']['WER']}%.")
    else:
        decision = ("Keep vadA (threshold 0.4, padding 300 ms). No variant is better by " + str(margin) + " WER points "
                    "(about 10 words on the P files) with GT not worse. Differences smaller than that can be luck with 651 words.")
    print("\n" + decision)

    names = list(results)
    cmp_head = ["variant", "total WER %", "total CER %", "P WER %", "P CER %", "GT WER %", "phrases correct %",
                "wrong", "missing", "extra", "P WER change vs vadA", "audio kept %"]
    cmp_rows = []
    for n in names:
        r = results[n]
        kept = sum(raws[n][f]["kept_s"] for f in files) / max(1e-9, sum(raws[n][f]["audio_s"] for f in files))
        cmp_rows.append([n, r["all"]["WER"], r["all"]["CER"], r["P"]["WER"], r["P"]["CER"], r["GT"]["WER"],
                         r["all"]["phrase_correct"], r["all"]["wrong"], r["all"]["missing"], r["all"]["extra"],
                         f"{r['P']['WER'] - base['P']['WER']:+.2f}" if base else "-", round(100 * kept, 1)])
    types = sorted({x["type"] for n in names for x in results[n]["rows"] if x["group"] == "P"})
    bytype = [["phrase type (P files)"] + names]
    for t in types:
        line = [t]
        for n in names:
            sel = [x for x in results[n]["rows"] if x["group"] == "P" and x["type"] == t]
            line.append(E.summ(sel)["WER"] if sel else "-")
        bytype.append(line)
    gel_rows = [["variant", "apply-gel phrases", "found (0 errors)", "VAD kept < half of the phrase time",
                 "wrong AND cut by VAD", "wrong but VAD kept it"]]
    for n in names:
        g = [x for x in gel if x[0] == n]
        gel_rows.append([n, len(g), sum(x[4] == 0 for x in g),
                         sum(x[5] is not None and x[5] < 0.5 for x in g),
                         sum(x[4] > 0 and x[5] is not None and x[5] < 0.5 for x in g),
                         sum(x[4] > 0 and x[5] is not None and x[5] >= 0.5 for x in g)])
    diff = [["file (P)"] + [f"{n} WER %" for n in names]]
    for f in files:
        v = [results[n]["by_file"][f]["WER"] for n in names]
        if max(v) - min(v) >= 10:
            diff.append([f] + v)
    if len(diff) == 1:
        diff.append(["no file differs by 10 points or more"] + [""] * len(names))
    sections = [("Decision", "text", decision),
                ("Comparison: turbo + prompt2 + VAD, four VAD settings (49 files)", "table", [cmp_head] + cmp_rows,
                 [50, 60, 60, 50, 50, 50, 70, 40, 50, 40, 75, 60]),
                ("WER % by phrase type, P files", "table", bytype),
                ("Does VAD cut the 'applying gel' phrase?", "table", gel_rows, [60, 90, 100, 170, 120, 130]),
                ("Files where the variants differ by 10 WER points or more", "table", diff),
                ("Settings", "text",
                 "All four: turbo, English, temperature 0, initial prompt = prompt2 ('" + T.PROMPT2 + "'), Silero VAD, "
                 "silence gap 500 ms, minimum speech 150 ms, speech pieces joined with 0.25 s gaps. "
                 "vadA threshold 0.4 and padding 300 ms (old setting); vadB threshold 0.3; vadC padding 500 ms; "
                 "vadD threshold 0.3 and padding 500 ms. Scoring: arts_scoring_v2 (contractions written out, in-order matching)."),
                ("Limits", "text",
                 "651 manual words, 49 files: the same files that were used to choose turbo and the prompt, so nothing here is "
                 "tested on new recordings. The 'kept by VAD' check uses the start and end times from your sheet, which can be "
                 "off by about 0.5 s.")]
    E.pdf(out / "report_vad_abcd.pdf", "VAD tuning (A-D), turbo + prompt2 - ARTS LS audio", sections)
    E.write_csv(out / "comparison_vad_abcd.csv", cmp_head, cmp_rows)
    print(f"\nDone. Open: {out / 'report_vad_abcd.pdf'} (also comparison_vad_abcd.csv, applying_gel_check.csv)")

if __name__ == "__main__":
    main()
