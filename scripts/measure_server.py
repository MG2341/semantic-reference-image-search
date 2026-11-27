"""Measure web-server cold start, peak memory and warm search latency.

Starts `uvicorn web:app` with the given interpreter, waits until it serves
requests, issues distinct text searches, and records peak RSS (server plus
children). The environment size (site-packages) is reported as a proxy for
container size; use `docker images` for the real image size.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import psutil

from _common import ROOT
from test_queries import QUERIES

WARM_QUERIES = [query for query in QUERIES[:60] if query.strip()][:20]


def _directory_mb(path: Path) -> float:
    total = sum(file.stat().st_size for file in path.rglob("*") if file.is_file())
    return round(total / 1024 / 1024, 1)


def _site_packages(python: Path) -> Path:
    output = subprocess.run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return Path(output)


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--label", required=True)
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--model-dir", type=Path, help="extra model files to count towards size")
    args = parser.parse_args()

    env = {**os.environ, "SEARCH_SNAPSHOT_DIR": str(ROOT / "search_snapshot")}
    env.update(item.split("=", 1) for item in args.env)
    base = f"http://127.0.0.1:{args.port}"

    started = time.perf_counter()
    process = subprocess.Popen(
        [str(args.python), "-m", "uvicorn", "web:app", "--port", str(args.port), "--workers", "1"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    peak = {"rss": 0}
    stop = threading.Event()

    def sample() -> None:
        try:
            parent = psutil.Process(process.pid)
            while not stop.is_set():
                try:
                    rss = parent.memory_info().rss + sum(
                        child.memory_info().rss for child in parent.children(recursive=True)
                    )
                    peak["rss"] = max(peak["rss"], rss)
                except psutil.Error:
                    pass
                time.sleep(0.02)
        except psutil.Error:
            pass

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    try:
        while True:
            try:
                _get(f"{base}/")
                break
            except OSError:
                if process.poll() is not None or time.perf_counter() - started > 300:
                    raise RuntimeError("server did not start")
                time.sleep(0.1)
        cold_start = time.perf_counter() - started

        _get(f"{base}/search?q={urllib.parse.quote('warm up')}&k=10")
        latencies = []
        for query in WARM_QUERIES:
            begin = time.perf_counter()
            _get(f"{base}/search?q={urllib.parse.quote(query)}&k=10")
            latencies.append((time.perf_counter() - begin) * 1000)
    finally:
        stop.set()
        sampler.join()
        process.terminate()
        process.wait(timeout=30)

    site_packages = _site_packages(args.python)
    result = {
        "label": args.label,
        "cold_start_s": round(cold_start, 2),
        "peak_rss_mb": round(peak["rss"] / 1024 / 1024),
        "warm_search_median_ms": round(statistics.median(latencies), 1),
        "warm_search_p95_ms": round(sorted(latencies)[int(len(latencies) * 0.95) - 1], 1),
        "site_packages_mb": _directory_mb(site_packages),
        "model_files_mb": _directory_mb(args.model_dir) if args.model_dir else 0,
    }
    output = ROOT / "baseline"
    output.mkdir(exist_ok=True)
    (output / f"measure_{args.label}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
