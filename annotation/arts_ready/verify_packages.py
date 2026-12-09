"""Verify the delivered ZIPs: integrity, portable names, checksums, then
extract all of them into a clean folder and run the kit's verifier there.

Writes zips/SHA256SUMS.txt, zips/package_manifest.json and
reports/package_verification.json.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

from annotation.arts_ready import common as C

NAME_OK = re.compile(r"[A-Za-z0-9_./+\-]+")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=C.DEFAULT_OUT)
    ap.add_argument("--python", default=sys.executable, help="interpreter with the training requirements")
    ap.add_argument("--extract-to", type=Path, default=None)
    ap.add_argument("--deep", action="store_true")
    args = ap.parse_args()
    zips = sorted((args.out / "zips").glob("ARTS_*_v1.zip"))
    results, sums = [], []
    for z in zips:
        r = dict(zip=z.name, bytes=z.stat().st_size)
        with zipfile.ZipFile(z) as zf:
            bad = zf.testzip()
            names = zf.namelist()
            r["entries"] = len(names)
            r["crc_ok"] = bad is None
            r["top_level"] = sorted({PurePosixPath(n).parts[0] for n in names})
            r["unsafe_names"] = [n for n in names if n.startswith("/") or "\\" in n or ".." in PurePosixPath(n).parts
                                 or not NAME_OK.fullmatch(n)][:10]
            r["zip64"] = any(i.file_size >= 0xFFFFFFFF for i in zf.infolist()) or z.stat().st_size >= 0xFFFFFFFF
        r["sha256"] = C.sha256_file(z)
        sums.append(f"{r['sha256']}  {z.name}")
        results.append(r)
        print(r["zip"], r["entries"], r["crc_ok"], r["unsafe_names"][:3], flush=True)
    (args.out / "zips" / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    C.write_json(args.out / "zips" / "package_manifest.json", results)
    target = args.extract_to or (args.out / "work" / "extract_test")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for z in zips:
        if z.name == "ARTS_Reports_v1.zip":
            continue
        with zipfile.ZipFile(z) as zf:
            zf.extractall(target)
    cmd = [args.python, str(target / "arts_training_kit" / "tools" / "verify_extracted.py"), "--root", str(target),
           "--out", str(target / "verify_extracted.json")] + (["--deep"] if args.deep else [])
    res = subprocess.run(cmd, capture_output=True, text=True)
    extracted = json.loads((target / "verify_extracted.json").read_text()) if (target / "verify_extracted.json").exists() else {}
    summary = dict(zips=results, all_crc_ok=all(r["crc_ok"] for r in results),
                   all_names_portable=not any(r["unsafe_names"] for r in results),
                   extracted_verification=dict(returncode=res.returncode, passed=extracted.get("passed"),
                                               failures=extracted.get("failures"), deep=args.deep,
                                               stderr_tail=res.stderr[-2000:]),
                   extracted_root="work/extract_test (local test extraction)")
    C.write_json(args.out / "reports" / "package_verification.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "zips"}, indent=1))
    return 0 if summary["all_crc_ok"] and summary["all_names_portable"] and extracted.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
