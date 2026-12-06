#!/usr/bin/env python3
"""Reproducible measurements behind the numbers quoted in SKILL.md and references/.

  python3 tools/bench.py               # writes benchmarks/results/<date>-<os>-<arch>.json
  python3 tools/bench.py --runs 3      # fewer repetitions

What it measures (each command N times, median wall time and median peak RSS via /usr/bin/time):

1. Resizing an 8000x6000 baseline JPEG to 800 px: `vips resize` vs `vips thumbnail` vs
   `vipsthumbnail`, `vipsthumbnail --linear`, and the same thumbnail from a progressive JPEG.
2. Encoded sizes of one 800x533 test image in common web formats/qualities.

Inputs are generated with libvips (perlin noise, fixed seed), so anyone can rerun this. Timings
depend on the machine; the JSON records libvips/pyvips versions, CPU, OS and run count.
"""
import argparse
import datetime
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import _common as C  # noqa: E402

TIME = "/usr/bin/time"


def run_timed(cmd, cwd):
    """(wall seconds, peak RSS bytes) of one run."""
    if sys.platform == "darwin":
        full = [TIME, "-l", *cmd]
    else:
        full = [TIME, "-v", *cmd]
    p = subprocess.run(full, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(cmd)}\n{p.stderr[-800:]}")
    err = p.stderr
    if sys.platform == "darwin":
        wall = float(re.search(r"([\d.]+) real", err).group(1))
        rss = int(re.search(r"(\d+)\s+maximum resident set size", err).group(1))          # bytes on macOS
    else:
        m = re.search(r"Elapsed \(wall clock\) time.*?: (?:(\d+):)?(\d+):([\d.]+)", err)
        h, mnt, s = m.groups()
        wall = (int(h or 0) * 3600) + int(mnt) * 60 + float(s)
        rss = int(re.search(r"Maximum resident set size \(kbytes\): (\d+)", err).group(1)) * 1024
    return wall, rss


def machine():
    cpu = platform.processor() or platform.machine()
    if sys.platform == "darwin":
        try:
            cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
        except Exception:
            pass
    elif Path("/proc/cpuinfo").exists():
        m = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        cpu = m.group(1).strip() if m else cpu
    return {"os": platform.platform(), "arch": platform.machine(), "cpu": cpu, "cpus": os.cpu_count()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out-dir", default=str(ROOT / "benchmarks" / "results"))
    a = ap.parse_args()
    if not Path(TIME).exists() or not shutil.which("vips") or not shutil.which("vipsthumbnail"):
        sys.exit("needs /usr/bin/time and the vips CLI tools (vips, vipsthumbnail)")
    pyvips = C.vips()
    work = Path(tempfile.mkdtemp(prefix="libvips-bench-"))
    try:
        # 1. inputs: 8000x6000 sRGB JPEG Q85, baseline and progressive (perlin seed 1)
        p = (pyvips.Image.perlin(8000, 6000, cell_size=300, seed=1) * 127 + 128).cast("uchar")
        big = p.bandjoin([p, p]).copy(interpretation="srgb")
        big.write_to_file(str(work / "big.jpg"), Q=85)
        big.write_to_file(str(work / "big-progressive.jpg"), Q=85, interlace=True)
        commands = {
            "vips resize 0.1": ["vips", "resize", "big.jpg", "o1.jpg", "0.1"],
            "vips thumbnail 800": ["vips", "thumbnail", "big.jpg", "o2.jpg", "800"],
            "vipsthumbnail -s 800": ["vipsthumbnail", "big.jpg", "-s", "800", "-o", "o3.jpg"],
            "vipsthumbnail -s 800 (progressive input)": ["vipsthumbnail", "big-progressive.jpg", "-s", "800", "-o", "o4.jpg"],
            "vipsthumbnail -s 800 --linear": ["vipsthumbnail", "big.jpg", "-s", "800", "--linear", "-o", "o5.jpg"],
        }
        timings = {}
        for name, cmd in commands.items():
            runs = [run_timed(cmd, work) for _ in range(a.runs)]
            timings[name] = {
                "median_seconds": round(statistics.median(r[0] for r in runs), 3),
                "median_peak_rss_mb": round(statistics.median(r[1] for r in runs) / 1048576, 1),
                "runs": [{"seconds": r[0], "peak_rss_bytes": r[1]} for r in runs],
            }
            print(f"{name:45s} {timings[name]['median_seconds']:6.3f} s  {timings[name]['median_peak_rss_mb']:7.1f} MB")

        # 2. encoded sizes of one deterministic 800x533 image
        small = pyvips.Image.thumbnail(str(work / "big.jpg"), 800).copy_memory()
        sizes = {}
        for label, suffix, kw in [("jpeg Q75", ".jpg", {"Q": 75}), ("jpeg Q82 optimize_coding", ".jpg", {"Q": 82, "optimize_coding": True}),
                                  ("webp Q80", ".webp", {"Q": 80}), ("avif Q50", ".avif", {"Q": 50}),
                                  ("heic Q50", ".heic", {"Q": 50}), ("jxl Q75", ".jxl", {"Q": 75}),
                                  ("png compression 9", ".png", {"compression": 9}), ("png palette", ".png", {"palette": True})]:
            try:
                sizes[label] = len(small.write_to_buffer(suffix, **kw))
            except pyvips.Error as e:
                sizes[label] = f"unavailable: {str(e).strip().splitlines()[-1]}"
        for k, v in sizes.items():
            print(f"{k:28s} {v if isinstance(v, str) else f'{v / 1024:.1f} KB'}")

        doc = {
            "date": datetime.date.today().isoformat(),
            "libvips": f"{pyvips.version(0)}.{pyvips.version(1)}.{pyvips.version(2)}",
            "pyvips": getattr(pyvips, "__version__", "?"),
            "vips_cli": subprocess.run(["vips", "--version"], capture_output=True, text=True).stdout.strip(),
            "machine": machine(),
            "runs_per_command": a.runs,
            "input": "8000x6000 sRGB JPEG Q85 from perlin(cell_size=300, seed=1), baseline and progressive",
            "timings": timings,
            "encoded_sizes_input": "thumbnail of the same JPEG to 800x533",
            "encoded_sizes_bytes": sizes,
            "script": "tools/bench.py",
        }
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        name = f"{doc['date']}-{sys.platform}-{platform.machine()}.json"
        (out / name).write_text(json.dumps(doc, indent=2) + "\n")
        print(f"wrote {out / name}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
