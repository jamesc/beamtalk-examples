#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Time the Beamtalk ports against the Game's Erlang programs, and print the README table.

    bench/bench.py [--runs N] [--scale smoke|default|game] [program ...]
    bench/bench.py --vs OTHER_BEAMTALK [--layouts N] [--runs N] [program ...]

Every number is wall-clock for one OS process with its stdout discarded, minus
the wall-clock of a do-nothing program started the same way (VM start-up and
code loading), best of N runs. Each program runs twice per language: on every
core, and on one (`ERL_FLAGS="+S 1"`, one scheduler), so the table shows both
how much each side gains from parallelism and a like-for-like one-core ratio. Beamtalk is built and run with `--optimize`
(release-speed code), as the Erlang programs are, so the comparison is
like for like. Nothing here runs in CI.

With `--vs`, the script compares two builds of the compiler and runtime (A/B)
and times each under several code layouts instead of one; see `sweep` below and
the README for why a single layout is not trustworthy.
"""
import argparse
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
WORK = PKG / "_build" / "bench"

# name -> (Beamtalk class, Erlang module, sizes, stdin?)
# sizes: smoke (a second or so), default (what the README table uses), game
# (the Game's own input; hours for most Beamtalk ports).
PROGRAMS = {
    "binary-trees": ("BinaryTrees", "binarytrees", dict(smoke=10, default=20, game=21), False),
    "fannkuch-redux": ("FannkuchRedux", "fannkuchredux", dict(smoke=7, default=11, game=12), False),
    "fasta": ("Fasta", "fasta", dict(smoke=1000, default=1_000_000, game=25_000_000), False),
    "k-nucleotide": ("KNucleotide", "knucleotide", dict(smoke=1000, default=250_000, game=25_000_000), True),
    "mandelbrot": ("Mandelbrot", "mandelbrot", dict(smoke=200, default=2000, game=16000), False),
    "n-body": ("NBody", "nbody", dict(smoke=1000, default=1_000_000, game=50_000_000), False),
    "pidigits": ("PiDigits", "pidigits", dict(smoke=30, default=10000, game=10000), False),
    "regex-redux": ("RegexRedux", "regexredux", dict(smoke=1000, default=500_000, game=5_000_000), True),
    "reverse-complement": ("Revcomp", "revcomp", dict(smoke=1000, default=250_000, game=25_000_000), True),
    "spectral-norm": ("SpectralNorm", "spectralnorm", dict(smoke=100, default=2000, game=5500), False),
}


ONE_CORE = {**os.environ, "ERL_FLAGS": "+S 1"}

# Pad sizes for the layout sweep: an unrelated module of N trivial functions,
# loaded before anything else, shifts where the JIT places every module loaded
# after it ("none" is the layout the single-run mode measures).
PADS = ["none", 1, 3, 7, 13, 23, 37, 53, 79, 113, 199, 257, 509]
# Two builds count as the same when both best and median are within this.
SAME = 0.03
# Below this (start-up subtracted) a time is mostly noise.
MIN_TIME = 0.3


def run(cmd, stdin=None, env=None, cwd=PKG):
    t = time.perf_counter()
    with open(os.devnull, "wb") as null:
        r = subprocess.run(cmd, stdin=stdin, stdout=null, stderr=subprocess.PIPE, cwd=cwd, env=env)
    elapsed = time.perf_counter() - t
    if r.returncode != 0:
        sys.exit(f"failed: {' '.join(map(str, cmd))}\n{r.stderr.decode()[-2000:]}")
    return elapsed


def best(cmd, runs, stdin_path=None, env=None, cwd=PKG):
    times = []
    for _ in range(runs):
        if stdin_path:
            with open(stdin_path, "rb") as f:
                times.append(run(cmd, stdin=f, env=env, cwd=cwd))
        else:
            times.append(run(cmd, env=env, cwd=cwd))
    return min(times)


def ratio(a, b):
    return f"{a / b:.1f}x" if b >= 0.05 else "n/a"


def make_pads(n, outdir):
    """Compile the pad modules for the first `n` layouts; answer [(label, ERL_AFLAGS)]."""
    layouts = []
    for pad in PADS[:n]:
        if pad == "none":
            layouts.append(("none", None))
            continue
        body = "\n".join(f"f{i}(X) -> X * {i} + erlang:phash2({{X,{i}}})." for i in range(pad))
        exports = ",".join(f"f{i}/1" for i in range(pad))
        src = outdir / f"pad{pad}.erl"
        src.write_text(f"-module(pad{pad}).\n-export([start/0,{exports}]).\nstart() -> ok.\n{body}\n")
        subprocess.run(["erlc", "-o", str(outdir), str(src)], check=True)
        layouts.append((str(pad), f"-pa {outdir} -s pad{pad} start"))
    return layouts


def layout_env(one_core, aflags):
    env = {k: v for k, v in os.environ.items() if k not in ("ERL_AFLAGS", "ERL_FLAGS")}
    if one_core:
        env["ERL_FLAGS"] = "+S 1"
    if aflags:
        env["ERL_AFLAGS"] = aflags
    return env


def delta(a, b):
    return f"{(b - a) / a * 100:+.0f}%" if a > 0 else "n/a"


def judge(ab, am, bb, bm):
    """The sweep's verdict on B against A, from each build's best and median."""
    if min(ab, bb) < MIN_TIME:
        return "too short to compare (use a larger scale)"
    best_diff, median_diff = (bb - ab) / ab, (bm - am) / am
    if max(abs(best_diff), abs(median_diff)) <= SAME:
        return "no significant difference"
    if min(best_diff, median_diff) < 0 < max(best_diff, median_diff):
        sides = ["faster" if d < 0 else "slower" for d in (best_diff, median_diff)]
        return f"mixed: best {sides[0]}, median {sides[1]} (check the spread)"
    return ("B slower" if best_diff + median_diff > 0 else "B faster") + " (check the spread)"


def sweep(args):
    """A/B: time each program under N layouts per build; report best, median and spread.

    A build is the `beamtalk` on PATH (A) or `--vs` (B). Each gets its own copy of
    the package so neither rebuilds the other's `_build`. Start-up is subtracted
    per layout (a do-nothing program under the same layout, measured once).
    """
    # Absolute: every run uses a package copy as its cwd, which would resolve a relative path there.
    builds = [(tag, shutil.which(b) or sys.exit(f"not found: {b}"))
              for tag, b in (("A", args.beamtalk), ("B", args.vs))]
    builds = [(tag, os.path.abspath(b)) for tag, b in builds]  # not resolve(): keep symlinks as given
    sweep_dir = WORK / "sweep"
    shutil.rmtree(sweep_dir, ignore_errors=True)
    sweep_dir.mkdir(parents=True)
    ebin = sweep_dir / "erlang"
    ebin.mkdir()
    subprocess.run(["erlc", "-o", str(ebin), *map(str, (PKG / "reference/erlang").glob("*.erl"))],
                   check=True, stderr=subprocess.DEVNULL)
    layouts = make_pads(args.layouts, sweep_dir)
    pkgs = {}
    for tag, binary in builds:
        pkgs[tag] = sweep_dir / f"pkg-{tag}"
        shutil.copytree(PKG, pkgs[tag], ignore=shutil.ignore_patterns("_build"))
        subprocess.run([binary, "build", "--optimize"], cwd=pkgs[tag], check=True, stdout=subprocess.DEVNULL)

    def timed(tag, extra, stdin_path, one_core, aflags):
        cmd = [dict(builds)[tag], "run", "--optimize", *extra]
        return best(cmd, args.runs, stdin_path, layout_env(one_core, aflags), cwd=pkgs[tag])

    print(f"A = {builds[0][1]}, B = {builds[1][1]}; profile --optimize; {len(layouts)} layouts "
          f"({', '.join(l for l, _ in layouts)}), best of {args.runs} per layout")
    print(f"Machine: {os.cpu_count()} cores, {platform.system()} {platform.release()}")
    print(f"Same build = best and median within {SAME:.0%} of each other.\n")
    print("| Program | Input | Cores | A best | A median | A worst | B best | B median | B worst "
          "| best B vs A | median B vs A | Verdict |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    baselines = {}  # start-up depends on (build, cores, layout) only: measure once
    with tempfile.TemporaryDirectory() as tmp:
        for name in args.programs:
            cls, emod, sizes, wants_stdin = PROGRAMS[name]
            n = sizes[args.scale]
            stdin_path = None
            if wants_stdin:
                stdin_path = Path(tmp) / f"fasta-{n}.txt"
                with open(stdin_path, "wb") as f:
                    subprocess.run(["erl", "-noshell", "-pa", str(ebin), "-eval",
                                    f'fasta:main(["{n}"]), halt().'], stdout=f, check=True)
            for one_core in (False, True):
                times = {"A": [], "B": []}
                for i, (_, aflags) in enumerate(layouts):
                    # Interleave the builds per layout (alternating who goes first), so machine
                    # drift does not land on one build.
                    for tag, _ in (builds if i % 2 == 0 else builds[::-1]):
                        key = (tag, one_core, aflags)
                        if key not in baselines:
                            baselines[key] = timed(tag, ["Baseline", "main:"], None, one_core, aflags)
                        times[tag].append(timed(tag, [cls, "main:", str(n)], stdin_path, one_core, aflags)
                                          - baselines[key])
                stats = {t: (min(v), statistics.median(v), max(v)) for t, v in times.items()}
                (ab, am, aw), (bb, bm, bw) = stats["A"], stats["B"]
                print(f"| {name} | {n:,} | {'1' if one_core else 'all'} | {ab:.2f}s | {am:.2f}s | {aw:.2f}s "
                      f"| {bb:.2f}s | {bm:.2f}s | {bw:.2f}s | {delta(ab, bb) if ab >= MIN_TIME else 'n/a'} "
                      f"| {delta(am, bm) if am >= MIN_TIME else 'n/a'} | {judge(ab, am, bb, bm)} |",
                      flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--scale", choices=["smoke", "default", "game"], default="default")
    ap.add_argument("--beamtalk", default="beamtalk", help="build A for --vs (default: beamtalk on PATH)")
    ap.add_argument("--vs", metavar="BEAMTALK", help="A/B: a second beamtalk binary to compare with build A "
                    "across code layouts (see the README)")
    ap.add_argument("--layouts", type=int, default=len(PADS), choices=range(1, len(PADS) + 1),
                    metavar=f"1..{len(PADS)}", help="code layouts per build with --vs (default: all)")
    ap.add_argument("programs", nargs="*", default=list(PROGRAMS))
    args = ap.parse_args()
    unknown = [p for p in args.programs if p not in PROGRAMS]
    if unknown:
        ap.error(f"unknown program: {', '.join(unknown)} (valid: {', '.join(PROGRAMS)})")
    if args.vs:
        return sweep(args)

    ebin = WORK / "erlang"
    ebin.mkdir(parents=True, exist_ok=True)
    subprocess.run(["beamtalk", "build", "--optimize"], cwd=PKG, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["erlc", "-o", str(ebin), *map(str, (PKG / "reference/erlang").glob("*.erl"))],
                   check=True, stderr=subprocess.DEVNULL)

    bt_base_cmd = ["beamtalk", "run", "--optimize", "Baseline", "main:"]
    erl_base_cmd = ["erl", "-noshell", "-pa", str(ebin), "-eval", "halt()."]
    base_bt = best(bt_base_cmd, args.runs)
    base_erl = best(erl_base_cmd, args.runs)
    base_bt1 = best(bt_base_cmd, args.runs, env=ONE_CORE)
    base_erl1 = best(erl_base_cmd, args.runs, env=ONE_CORE)

    otp = subprocess.run(["erl", "-noshell", "-eval",
                          'io:format("~s",[erlang:system_info(otp_release)]),halt().'],
                         capture_output=True, text=True).stdout
    cpu = platform.processor() or platform.machine()
    try:
        cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except (OSError, StopIteration):
        pass
    print(f"Beamtalk profile: --optimize")
    print(f"Machine: {cpu}, {os.cpu_count()} cores, {platform.system()} {platform.release()}; OTP {otp}")
    print(f"Start-up subtracted: Beamtalk {base_bt:.2f}s ({base_bt1:.2f}s on one core), "
          f"Erlang {base_erl:.2f}s ({base_erl1:.2f}s on one core)\n")
    print("| Program | Input | Beamtalk | Beamtalk 1 core | Erlang | Erlang 1 core "
          "| Beamtalk / Erlang | Beamtalk / Erlang, 1 core | Beamtalk speed-up | Erlang speed-up |")
    print("|---|---|---|---|---|---|---|---|---|---|")

    with tempfile.TemporaryDirectory() as tmp:
        for name in args.programs:
            cls, emod, sizes, wants_stdin = PROGRAMS[name]
            n = sizes[args.scale]
            stdin_path = None
            if wants_stdin:
                stdin_path = Path(tmp) / f"fasta-{n}.txt"
                with open(stdin_path, "wb") as f:
                    subprocess.run(["erl", "-noshell", "-pa", str(ebin), "-eval",
                                    f'fasta:main(["{n}"]), halt().'], stdout=f, check=True)
            bt_cmd = ["beamtalk", "run", "--optimize", cls, "main:", str(n)]
            earg = '["x"]' if emod == "revcomp" else ('[]' if wants_stdin else f'["{n}"]')
            erl_cmd = ["erl", "-noshell", "-pa", str(ebin), "-eval", f"{emod}:main({earg}), halt()."]
            bt = best(bt_cmd, args.runs, stdin_path) - base_bt
            bt1 = best(bt_cmd, args.runs, stdin_path, env=ONE_CORE) - base_bt1
            er = best(erl_cmd, args.runs, stdin_path) - base_erl
            er1 = best(erl_cmd, args.runs, stdin_path, env=ONE_CORE) - base_erl1
            print(f"| {name} | {n:,} | {bt:.2f}s | {bt1:.2f}s | {er:.2f}s | {er1:.2f}s "
                  f"| {ratio(bt, er)} | {ratio(bt1, er1)} | {ratio(bt1, bt)} | {ratio(er1, er)} |",
                  flush=True)


if __name__ == "__main__":
    main()
