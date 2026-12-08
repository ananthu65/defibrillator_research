#!/usr/bin/env python3
"""ARTS: choose the suitable Whisper model (49 LS files, pretrained models only).

Method: whole file, no time stamps. Your phrases (rows of truth.csv, in order) are matched
against Whisper's full transcript of the file. Errors = wrong / missing words and extra words
inside a phrase. Extra words before/after a phrase or between phrases are free.

  python arts_scoring_v2.py                 # run all models, then score and compare
  python arts_scoring_v2.py --check         # only check truth.csv, audio and saved outputs
  python arts_scoring_v2.py --score-only    # no Whisper, score what is already saved
  python arts_scoring_v2.py --models base small
"""
import argparse, csv, gc, json, re, time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = ["tiny.en", "tiny", "base.en", "base", "small.en", "small",
          "medium.en", "medium", "turbo", "large-v3"]
SIZE = {"tiny": 1, "base": 2, "small": 3, "medium": 4, "turbo": 5, "large-v3": 6}
IDS = [f"P{i:02d}_LS" for i in range(1, 39)] + [f"GT{i:02d}_LS" for i in range(1, 12)]
MEDIA = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".mp4", ".mov"}
MAXEXTRA = 8  # a phrase may stretch over at most (its length + 8) Whisper words

# ---------------------------------------------------------------- text clean-up
ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen").split()
TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty", 6: "sixty", 7: "seventy",
        8: "eighty", 9: "ninety"}

def num_words(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    return " ".join(ONES[int(c)] for c in str(n))

def norm(text):
    """lowercase, hyphen -> space, digits -> words, no punctuation. Returns a word list."""
    t = text.lower().replace("₂", "2").replace("-", " ").replace("'", "")
    t = re.sub(r"\d+", lambda m: " " + num_words(int(m.group())) + " ", t)
    return re.sub(r"[^a-z ]+", " ", t).split()

# ---------------------------------------------------------------- truth sheet
def load_truth(path):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            rows = list(csv.reader(open(path, newline="", encoding=enc)))
            break
        except UnicodeDecodeError:
            continue
    head = next((i for i, r in enumerate(rows)
                 if any("video" in c.lower() for c in r) and any("transcript" in c.lower() for c in r)), None)
    if head is None:
        raise SystemExit("truth.csv: header row not found (need 'Video ID' and 'Ground-truth transcript').")
    h = [c.lower() for c in rows[head]]
    ci = next(i for i, c in enumerate(h) if "video" in c)
    ct = next(i for i, c in enumerate(h) if "transcript" in c)
    cs = next((i for i, c in enumerate(h) if c.startswith("start")), None)
    ce = next((i for i, c in enumerate(h) if c.startswith("end")), None)

    def fl(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    truth, warnings, cur = {}, [], None
    for n, r in enumerate(rows[head + 1:], head + 2):
        r = r + [""] * (len(h) + 1)
        vid = r[ci].strip().upper()
        if vid:
            if re.fullmatch(r"(P|GT)\d+_LS", vid):
                cur = vid
            else:
                continue  # a note or another header row
        text = r[ct].strip()
        if not text or cur not in IDS:
            continue
        if "unclear" in text.lower():
            warnings.append(f"row {n} {cur}: '{text}' marked unclear - not scored")
            continue
        if text.startswith("#") or text.startswith("="):
            warnings.append(f"row {n} {cur}: '{text}' looks like a spreadsheet error - not scored")
            continue
        tok = norm(text)
        if not tok:
            warnings.append(f"row {n} {cur}: '{text}' has no words - not scored")
            continue
        truth.setdefault(cur, []).append({"raw": text, "tok": tok, "type": phrase_type(" ".join(tok)),
                                         "s": fl(r[cs]) if cs is not None else None,
                                         "e": fl(r[ce]) if ce is not None else None})
    return truth, warnings

def phrase_type(t):
    if re.search(r"\boxygen\b|\bfree flow", t): return "oxygen away"
    if re.search(r"\b(others?|everyone|everybody|all)( else)?( stand)? (away|clear)\b|\bstand clear\b", t): return "stand clear / others away"
    if re.search(r"\bstop\b", t): return "stop CPR"
    if re.search(r"\bcontinue\b", t): return "continue CPR"
    if re.search(r"\b(start|resume|restart)\b", t): return "start CPR"
    if re.search(r"\bcharg", t): return "charge"
    if re.search(r"\bgel\b|\bpads?\b", t): return "apply gel"
    if re.search(r"\bshock\b", t): return "shock"
    return "other"

# ---------------------------------------------------------------- matching
def align(ref, hyp):
    """Word edit distance with operations: ok / sub / del (missing) / ins (extra)."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): d[i][0] = i
    for j in range(m + 1): d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i-1][j-1] + (ref[i-1] != hyp[j-1]), d[i-1][j] + 1, d[i][j-1] + 1)
    ops, i, j = [], n, m
    while i or j:
        if i and j and d[i][j] == d[i-1][j-1] + (ref[i-1] != hyp[j-1]):
            ops.append(("ok" if ref[i-1] == hyp[j-1] else "sub", ref[i-1], hyp[j-1])); i -= 1; j -= 1
        elif i and d[i][j] == d[i-1][j] + 1:
            ops.append(("del", ref[i-1], None)); i -= 1
        else:
            ops.append(("ins", None, hyp[j-1])); j -= 1
    return d[n][m], ops[::-1]

def lev(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j-1] + (x != y), prev[j] + 1, cur[j-1] + 1))
        prev = cur
    return prev[-1]

def place_phrases(phr, W):
    """Best in-order placement of all phrases in the Whisper words W (minimum total errors).
    Returns [(i, j)] = phrase k uses W[i:j]. Words outside the pieces are free."""
    n, INF = len(W), 10 ** 9
    g, gq = [0] * (n + 1), [0] * (n + 1)
    starts, prevs, f = [], [], [0] * (n + 1)
    for ph in phr:
        m = len(ph)
        f, st = [INF] * (n + 1), [0] * (n + 1)
        for i in range(n + 1):
            L = min(n - i, m + MAXEXTRA)
            prev = list(range(L + 1))
            for a in range(1, m + 1):
                cur = [a] + [0] * L
                for b in range(1, L + 1):
                    cur[b] = min(prev[b-1] + (ph[a-1] != W[i+b-1]), prev[b] + 1, cur[b-1] + 1)
                prev = cur
            for b in range(L + 1):
                c = g[i] + prev[b]
                if c < f[i + b]:
                    f[i + b], st[i + b] = c, i
        starts.append(st); prevs.append(gq)
        g, gq, best, bq = [0] * (n + 1), [0] * (n + 1), INF, 0
        for q in range(n + 1):
            if f[q] < best: best, bq = f[q], q
            g[q], gq[q] = best, bq
    if not phr:
        return []
    j = min(range(n + 1), key=lambda x: (f[x], x))
    res = [None] * len(phr)
    for k in reversed(range(len(phr))):
        i = starts[k][j]
        res[k] = (i, j)
        if k:
            j = prevs[k][i]
    return res

def refine(ph, W, i, j, lo, hi, cost):
    """Same number of errors, but prefer the span that shows the wrong or extra words inside the
    phrase (e.g. 'oxygen way' as one wrong word, not one missing word). Only for partly right phrases."""
    m = len(ph)
    if not 0 < cost < m:
        return i, j
    best, bi, bj = None, i, j
    for i2 in range(max(lo, i - m - 2), min(hi, j + m + 2) + 1):
        for j2 in range(i2, min(hi, i2 + m + MAXEXTRA, j + m + 2) + 1):
            c, ops = align(ph, W[i2:j2])
            if c != cost:
                continue
            mt = sum(o[0] == "ok" for o in ops)
            key = (mt, (j2 - i2) if mt else 0)
            if best is None:
                best = key if (i2, j2) == (i, j) else None
            if best is None or key > best:
                best, bi, bj = key, i2, j2
    return bi, bj

def score_file(fid, phrases, text):
    W = norm(text)
    rows = []
    toks = [p["tok"] for p in phrases]
    spans = place_phrases(toks, W)
    lo = 0
    for k, p in enumerate(phrases):
        i, j = spans[k]
        cost, _ = align(p["tok"], W[i:j])
        hi = spans[k + 1][0] if k + 1 < len(spans) else len(W)
        swapped = None
        m = len(p["tok"])
        if 0 < cost < 2 and m >= 2:  # same words in the wrong order = 2 errors
            for a in range(max(lo, i - m), min(hi, j + m) - m + 1):
                w = W[a:a + m]
                if w != p["tok"] and sorted(w) == sorted(p["tok"]):
                    swapped = a
                    break
        if swapped is not None:
            i, j = swapped, swapped + m
            bad = [x for x in range(m) if W[i + x] != p["tok"][x]][:2]
            ops = [("sub", p["tok"][x], W[i + x]) if x in bad else ("ok", p["tok"][x], W[i + x])
                   for x in range(m)]
            cost = 2
        else:
            i, j = refine(p["tok"], W, i, j, max(lo, 0), hi, cost)
            cost, ops = align(p["tok"], W[i:j])
        lo = j
        ref_s, hyp_s = " ".join(p["tok"]), " ".join(W[i:j])
        rows.append({"file": fid, "group": "GT" if fid.startswith("GT") else "P", "type": p["type"],
                     "manual": ref_s, "whisper": hyp_s, "n": len(p["tok"]),
                     "wrong": sum(o[0] == "sub" for o in ops), "missing": sum(o[0] == "del" for o in ops),
                     "extra": sum(o[0] == "ins" for o in ops), "errs": cost,
                     "cn": len(ref_s), "cerrs": lev(ref_s, hyp_s), "ops": ops})
    return rows

def pct(a, b):
    return round(100.0 * a / b, 2) if b else 0.0

def summ(rows):
    N, C = sum(r["n"] for r in rows), sum(r["cn"] for r in rows)
    return {"phrases": len(rows), "words": N, "wrong": sum(r["wrong"] for r in rows),
            "missing": sum(r["missing"] for r in rows), "extra": sum(r["extra"] for r in rows),
            "WER": pct(sum(r["errs"] for r in rows), N), "CER": pct(sum(r["cerrs"] for r in rows), C),
            "phrase_correct": pct(sum(r["errs"] == 0 for r in rows), len(rows))}

def score_model(model, truth, files, raw):
    rows = []
    for f in files:
        rows += score_file(f, truth[f], raw[f]["text"])
    proc = sum(raw[f].get("proc_s", 0) for f in files)
    audio = sum(raw[f].get("audio_s", 0) for f in files)
    ops = [o for r in rows for o in r["ops"]]
    by_file = {f: summ([r for r in rows if r["file"] == f]) for f in files}
    by_type = {t: summ([r for r in rows if r["type"] == t]) for t in sorted({r["type"] for r in rows})}
    return {"model": model, "rows": rows, "all": summ(rows),
            "P": summ([r for r in rows if r["group"] == "P"]),
            "GT": summ([r for r in rows if r["group"] == "GT"]),
            "rtf": round(proc / audio, 3) if audio else None,
            "by_file": by_file, "by_type": by_type,
            "missing": Counter(o[1] for o in ops if o[0] == "del"),
            "wrong": Counter(f"{o[1]} -> {o[2]}" for o in ops if o[0] == "sub"),
            "extra": Counter(o[2] for o in ops if o[0] == "ins")}

# ---------------------------------------------------------------- Whisper runs
def load_raw(out, model, files):
    d, raw = out / model / "raw", {}
    for f in files:
        p = d / f"{f}.json"
        if not p.exists():
            return None
        raw[f] = json.loads(p.read_text())
    return raw

def run_model(out, model, files, audio, device, torch, whisper):
    d = out / model / "raw"
    d.mkdir(parents=True, exist_ok=True)
    todo = [f for f in files if not (d / f"{f}.json").exists()]
    if not todo:
        print(f"[{model}] all {len(files)} files already done", flush=True)
        return
    print(f"[{model}] running {len(todo)} files ({len(files) - len(todo)} already done)", flush=True)
    m = whisper.load_model(model, device=device)
    try:
        for f in todo:
            wav = whisper.load_audio(str(audio[f]))
            t0 = time.time()
            r = m.transcribe(wav, language="en", word_timestamps=True, temperature=0.0,
                             condition_on_previous_text=False, fp16=device == "cuda")
            data = {"proc_s": time.time() - t0, "audio_s": len(wav) / 16000, "text": r["text"],
                    "words": [{"word": w["word"], "start": round(float(w["start"]), 2),
                               "end": round(float(w["end"]), 2)}
                              for s in r["segments"] for w in s.get("words", [])]}
            (d / f"{f}.json").write_text(json.dumps(data, indent=1))
            print(f"[{model}] {f}: {r['text'].strip()[:110]}", flush=True)
    finally:
        del m
        gc.collect()
        if device == "cuda":
            torch.cuda.empty_cache()

# ---------------------------------------------------------------- output files
def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)

def f2(x):
    return "-" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))

def total_transcript_csv(folder, res):
    path = folder / f"{res['model']}_total_transcript.csv"
    head = ["file", "group", "manual_text", "whisper_text", "words", "wrong", "missing", "extra",
            "word_errors", "WER_%", "char_errors", "CER_%"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        for r in res["rows"]:
            w.writerow([r["file"], r["group"], r["manual"], r["whisper"], r["n"], r["wrong"], r["missing"],
                        r["extra"], r["errs"], pct(r["errs"], r["n"]), r["cerrs"], pct(r["cerrs"], r["cn"])])
        w.writerow([])
        w.writerow(["TOTALS", "", "", "", "words", "wrong", "missing", "extra", "WER_%", "", "CER_%",
                    "phrase_correct_%"])
        for name, key in (("ALL files", "all"), ("P files", "P"), ("GT files", "GT")):
            s = res[key]
            w.writerow([name, "", f"{s['phrases']} phrases", "", s["words"], s["wrong"], s["missing"],
                        s["extra"], s["WER"], "", s["CER"], s["phrase_correct"]])
        w.writerow(["real_time_factor", "", "", "", res["rtf"]])

def pdf(path, title, sections):
    """sections: (heading, 'text', str) | (heading, 'table', rows, widths) | (heading, 'draw', Drawing)"""
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=7.5, leading=9)
    story = [Paragraph(escape(title), st["Title"])]
    for sec in sections:
        story += [Spacer(1, 8), Paragraph(escape(sec[0]), st["Heading2"])]
        if sec[1] == "text":
            story.append(Paragraph(escape(sec[2]), st["BodyText"]))
        elif sec[1] == "draw":
            story.append(sec[2])
        else:
            data = [[Paragraph(escape(f2(c)), small) for c in r] for r in sec[2]]
            t = Table(data, colWidths=sec[3] if len(sec) > 3 else None, repeatRows=1)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(t)
    SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=36, rightMargin=36,
                      topMargin=36, bottomMargin=36).build(story)

NOTE = ("WER = (wrong + missing + extra-inside words) / words you typed. CER = the same on letters "
        "(spaces included). Phrase correct = phrases with zero word errors. Your typed phrases are matched "
        "in order against Whisper's full text of the file. Extra Whisper words before/after a phrase or "
        "between phrases are not errors; an extra word inside a phrase is one error. Real-time factor = "
        "processing time / audio length (lower is faster; depends on the GPU and other users of ada).")

def top(counter, k=12):
    items = counter.most_common(k)
    return [["item", "count"]] + [[a, b] for a, b in items] if items else [["item", "count"], ["none", 0]]

def model_report(folder, res, warnings):
    a = res["all"]
    summary = [["", "files/phrases", "words", "WER %", "CER %", "phrase correct %", "wrong", "missing", "extra"]]
    for name, key in (("All files", "all"), ("P files", "P"), ("GT files", "GT")):
        s = res[key]
        summary.append([name, s["phrases"], s["words"], s["WER"], s["CER"], s["phrase_correct"],
                        s["wrong"], s["missing"], s["extra"]])
    summary.append(["Real-time factor", res["rtf"], "", "", "", "", "", "", ""])
    types = [["phrase type", "phrases", "words", "WER %", "CER %", "phrase correct %"]]
    for t, s in res["by_type"].items():
        types.append([t, s["phrases"], s["words"], s["WER"], s["CER"], s["phrase_correct"]])
    files = [["file", "phrases", "words", "word errors", "WER %", "CER %", "phrase correct %"]]
    for f, s in res["by_file"].items():
        files.append([f, s["phrases"], s["words"], s["wrong"] + s["missing"] + s["extra"],
                      s["WER"], s["CER"], s["phrase_correct"]])
    pdf(folder / f"report_{res['model']}.pdf", f"Whisper {res['model']} - ARTS LS audio", [
        ("Summary", "table", summary, [90] + [75] * 8),
        ("How it is measured", "text", NOTE),
        ("By phrase type", "table", types, [150] + [90] * 5),
        ("Most common missing words", "table", top(res["missing"]), [200, 80]),
        ("Most common wrong words (typed -> Whisper)", "table", top(res["wrong"]), [200, 80]),
        ("Most common extra words inside phrases", "table", top(res["extra"]), [200, 80]),
        ("Per file", "table", files, [90] + [85] * 6),
        ("Sheet warnings", "table", [["warning"]] + [[w] for w in warnings] if warnings else [["warning"], ["none"]],
         [700])])

def choose(results, margin):
    best = min(results, key=lambda r: (r["all"]["WER"], r["all"]["CER"]))
    bestP = min(r["P"]["WER"] for r in results)
    cand = [r for r in results if r["all"]["WER"] <= best["all"]["WER"] + margin
            and r["P"]["WER"] <= bestP + margin]
    pick = min(cand, key=lambda r: (SIZE[r["model"].split(".")[0]], r["rtf"] or 0, r["all"]["WER"]))
    why = (f"Lowest WER: {best['model']} ({best['all']['WER']}%). Models within {margin} points of the best WER "
           f"(also on P files): {', '.join(r['model'] for r in cand)}. Of these the smallest and fastest is "
           f"{pick['model']} (WER {pick['all']['WER']}%, P files {pick['P']['WER']}%, GT files "
           f"{pick['GT']['WER']}%, real-time factor {pick['rtf']}).")
    return pick, why

def comparison(out, results, skipped, warnings, margin):
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    results = sorted(results, key=lambda r: (r["all"]["WER"], r["all"]["CER"], r["rtf"] or 0))
    names = [r["model"] for r in results]
    head = ["rank", "model", "WER %", "CER %", "phrase correct %", "P files WER %", "GT files WER %",
            "words", "real-time factor"]
    table = [[i, r["model"], r["all"]["WER"], r["all"]["CER"], r["all"]["phrase_correct"], r["P"]["WER"],
              r["GT"]["WER"], r["all"]["words"], r["rtf"]] for i, r in enumerate(results, 1)]
    write_csv(out / "comparison_whisper.csv", head, table)
    # every phrase, every model side by side
    phrases = [(r["file"], r["manual"]) for r in results[0]["rows"]]
    cols = {r["model"]: r["rows"] for r in results}
    rows = []
    for k, (f, manual) in enumerate(phrases):
        line = [f, manual]
        for m in names:
            x = cols[m][k]
            line.append(x["whisper"] + (" *" if x["errs"] else ""))
        rows.append(line)
    write_csv(out / "comparison_transcripts.csv", ["file", "manual_text"] + names, rows)
    d = Drawing(720, 250)
    c = VerticalBarChart()
    c.x, c.y, c.width, c.height = 40, 50, 660, 170
    c.data = [[r["all"]["WER"] for r in results], [r["all"]["CER"] for r in results]]
    c.categoryAxis.categoryNames = names
    c.valueAxis.valueMin = 0
    c.bars[0].fillColor, c.bars[1].fillColor = colors.HexColor("#2b6cb0"), colors.HexColor("#dd6b20")
    c.categoryAxis.labels.fontSize = 8
    d.add(c)
    d.add(String(50, 235, "blue = WER %, orange = CER % (lower is better)", fontSize=9))
    types = sorted({t for r in results for t in r["by_type"]})
    bytype = [["phrase type"] + names] + [[t] + [r["by_type"][t]["WER"] if t in r["by_type"] else "-"
                                                 for r in results] for t in types]
    best3 = []
    for r in results[:3]:
        best3 += [(f"{r['model']}: most common missing words", "table", top(r["missing"], 8), [200, 80]),
                  (f"{r['model']}: most common wrong words", "table", top(r["wrong"], 8), [200, 80])]
    pick, why = choose(results, margin)
    notes = []
    if skipped:
        notes.append("Not compared (incomplete or failed): " + ", ".join(skipped))
    notes += warnings
    pdf(out / "comparison_whisper.pdf", "Whisper model comparison - ARTS LS audio", [
        ("Recommended model", "text", f"{pick['model']}. {why} With about {results[0]['all']['words']} "
         "manual words, differences of a few points are not reliable. Agree the margin with your supervisors."),
        ("Ranking (lowest WER first)", "table", [head] + table, [40, 90, 70, 70, 100, 90, 90, 60, 90]),
        ("WER and CER by model", "draw", d),
        ("WER % by phrase type", "table", bytype),
        ("How it is measured", "text", NOTE)] + best3 + [
        ("Warnings", "table", [["warning"]] + [[n] for n in notes] if notes else [["warning"], ["none"]], [700])])
    return pick

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", default=str(HERE / "audio_fils"))
    ap.add_argument("--truth", default=str(HERE / "truth.csv"))
    ap.add_argument("--out", default=str(HERE / "results_whisper"))
    ap.add_argument("--models", nargs="+", default=MODELS)
    ap.add_argument("--margin", type=float, default=2.5, help="WER points for 'about as good'")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--score-only", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)

    truth, warnings = load_truth(a.truth)
    audio = {f.stem.upper(): f for f in sorted(Path(a.audio).rglob("*")) if f.suffix.lower() in MEDIA}
    files = []
    for f in IDS:
        if f not in truth:
            warnings.append(f"{f}: no scored phrases in truth.csv - skipped")
        elif f not in audio and not a.score_only and not a.check:
            warnings.append(f"{f}: audio file not found - skipped")
        elif f in audio or a.score_only or a.check:
            files.append(f)
    if not a.score_only and not a.check:
        files = [f for f in files if f in audio]
    print("\n".join(warnings))
    words = sum(len(p["tok"]) for f in files for p in truth[f])
    print(f"\n{len(files)} of {len(IDS)} files, {sum(len(truth[f]) for f in files)} phrases, {words} manual words.")
    print(f"audio files found: {len(audio)}")
    for m in a.models:
        d = out / m / "raw"
        have = sum((d / f"{f}.json").exists() for f in files)
        print(f"  {m}: {have}/{len(files)} files already saved")
    if a.check:
        return

    if not a.score_only:
        import torch, whisper
        from reportlab.platypus import Table  # fail now, not after hours of running
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print("device:", device, flush=True)
        for m in a.models:
            try:
                run_model(out, m, files, audio, device, torch, whisper)
            except Exception as e:  # for example GPU out of memory: carry on with the next model
                print(f"[{m}] FAILED: {e}", flush=True)
            raw = load_raw(out, m, files)
            if raw:
                (out / m).mkdir(parents=True, exist_ok=True)
                res = score_model(m, truth, files, raw)
                total_transcript_csv(out / m, res)
                model_report(out / m, res, warnings)
                print(f"[{m}] WER {res['all']['WER']}%  CER {res['all']['CER']}%  "
                      f"phrase correct {res['all']['phrase_correct']}%  RTF {res['rtf']}", flush=True)

    results, skipped = [], []
    for m in a.models:
        raw = load_raw(out, m, files)
        if raw is None:
            skipped.append(m)
            continue
        res = score_model(m, truth, files, raw)
        if a.score_only:
            (out / m).mkdir(parents=True, exist_ok=True)
            total_transcript_csv(out / m, res)
            model_report(out / m, res, warnings)
        results.append(res)
    if results:
        pick = comparison(out, results, skipped, warnings, a.margin)
        print(f"\nDone. Recommended: {pick['model']}. Results in {out}")
    else:
        print("\nNo complete model to compare.")
    if skipped:
        print("NOT finished (no comparison):", " ".join(skipped))

if __name__ == "__main__":
    main()
