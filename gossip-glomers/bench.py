#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Actor-messaging benchmark: messages per op and latency under Maelstrom.

  bench.py run     [--out DIR] [--meta k=v ...]
  bench.py compare results.json [--baseline base.json] [--summary FILE] [--defer --over-out FILE]
  bench.py confirm second.json --first first.json [--baseline base.json]
                   [--summary FILE] [--merged-out FILE]

`run` runs broadcast 3d and 3e, kafka 5c and txn 6c through ./run, with each
challenge's own parameters (6c without its partition, see ./run), and writes DIR/results.json and DIR/report.md
(DIR defaults to bench-out). `compare` and `confirm` follow the vs-elixir
nightly in jamesc/beamtalk (scripts/ci/vs_elixir_nightly.py): the same
`{"meta": ..., "rows": {id: ...}}` results, compared with the last passing
night; a metric over its threshold fails only when a second measurement on
another runner is over it too. README.md, "Benchmark", has the thresholds and
the run-to-run variance behind them.
"""
import argparse
import datetime
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Row id: (./run challenge, label, client ops to time). A broadcast run is timed
# by Maelstrom's stable latencies instead (how long until every node has a
# value), so it has no ops to time.
ROWS = {
    "3d": ("broadcast-d", "Broadcast, 100 ms gossip", ()),
    "3e": ("broadcast-e", "Broadcast, 400 ms gossip", ()),
    "5c": ("kafka-c", "Kafka-style log, owned keys", ("send", "poll")),
    "6c": ("txn-c-steady", "Transactions, read committed, no partition", ("txn",)),
}


# ── EDN, as far as Maelstrom writes it ──────────────────────────────

EDN_TOKEN = re.compile(r'[\s,]+|(#\{|[{}\[\]()]|"(?:\\.|[^"\\])*"|[^\s,{}\[\]()"]+)')
CLOSE = {"{": "}", "[": "]", "(": ")", "#{": "}"}


def read_edn(text):
    """The first EDN value in `text`. Keywords keep their colon, as strings."""
    tokens = (m.group(1) for m in EDN_TOKEN.finditer(text) if m.group(1))

    def value(token):
        if token in CLOSE:
            items = []
            for item in tokens:
                if item == CLOSE[token]:
                    break
                items.append(value(item))
            if token == "{":
                return {hashable(k): v for k, v in zip(items[::2], items[1::2])}
            return items
        if token.startswith('"'):
            return token[1:-1]
        if token in ("nil", "true", "false"):
            return {"nil": None, "true": True, "false": False}[token]
        if token.startswith("#"):  # a tagged value: keep the value
            return value(next(tokens))
        for number in (int, float):
            try:
                return number(token)
            except ValueError:
                pass
        return token

    return value(next(tokens))


def hashable(key):
    return tuple(map(hashable, key)) if isinstance(key, list) else key


# ── One run's figures ───────────────────────────────────────────────

def percentile(ordered, q):
    """Nearest-rank percentile of a sorted, non-empty list."""
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def latencies(history_lines, f):
    """Milliseconds from invocation to :ok of every `f` op, sorted."""
    open_ops, out = {}, []
    for line in history_lines:
        if not line.strip():
            continue
        op = read_edn(line)
        process = op[":process"]
        if op[":type"] == ":invoke":
            open_ops[process] = (op[":f"], op[":time"])
            continue
        invoked = open_ops.pop(process, None)
        if invoked and invoked[0] == ":" + f and op[":type"] == ":ok":
            out.append((op[":time"] - invoked[1]) / 1e6)
    return sorted(out)


def figures(results, history_lines, ops):
    """A row's metrics from Maelstrom's results.edn and history.edn."""
    row = {
        "msgs_per_op": results[":net"][":all"][":msgs-per-op"],
        "server_msgs_per_op": results[":net"][":servers"][":msgs-per-op"],
        "availability": results[":availability"][":ok-fraction"],
    }
    if not ops:
        stable = results[":workload"][":stable-latencies"]
        row.update(median_ms=stable[0.5], p99_ms=stable[0.99], max_ms=stable[1])
        return row
    history = list(history_lines)
    for f in ops:
        times = latencies(history, f)
        if not times:
            raise ValueError(f"no :ok {f} in the history")
        prefix = "" if len(ops) == 1 else f + "_"
        row[prefix + "median_ms"] = percentile(times, 0.5)
        row[prefix + "p99_ms"] = percentile(times, 0.99)
        row[prefix + "max_ms"] = times[-1]
    return row


# ── Running ─────────────────────────────────────────────────────────

def first_line(command):
    """The first line a command prints, on either stream."""
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    lines = [l for l in (done.stdout + done.stderr).splitlines() if l and not l.startswith("Picked up ")]
    return lines[0]


def machine():
    """The hardware and runtime versions recorded with every result."""
    cpu, memory = platform.processor() or platform.machine(), "?"
    if os.path.exists("/proc/cpuinfo"):
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            cpu = next((l.split(":", 1)[1].strip() for l in f if l.startswith("model name")), cpu)
        with open("/proc/meminfo", encoding="utf-8") as f:
            memory = f"{int(f.readline().split()[1]) / 2**20:.0f} GiB"
    return {
        "cpu": cpu,
        "cores": str(os.cpu_count()),
        "memory": memory,
        "os": platform.platform(),
        "beamtalk": first_line(["beamtalk", "--version"]),
        "otp": first_line(["erl", "-noshell", "-eval",
                           'io:format("~s, ERTS ~s~n", [erlang:system_info(otp_release), '
                           'erlang:system_info(version)]), halt().']),
        "java": first_line(["java", "-version"]),
    }


def run_row(rid, out):
    """Run one challenge and return its row. The Maelstrom log goes to `out`."""
    challenge, label, ops = ROWS[rid]
    log = os.path.join(out, rid + ".log")
    print(f"{rid}: ./run {challenge}", flush=True)
    with open(log, "w", encoding="utf-8") as f:
        status = subprocess.run([os.path.join(HERE, "run"), challenge], stdout=f, stderr=subprocess.STDOUT).returncode
    if status != 0:
        with open(log, encoding="utf-8", errors="replace") as f:
            sys.stderr.write("".join(f.readlines()[-60:]))
        raise SystemExit(f"{rid}: ./run {challenge} failed with status {status}; see {log}")
    latest = os.path.join(HERE, "store", "latest")
    with open(os.path.join(latest, "results.edn"), encoding="utf-8") as f:
        results = read_edn(f.read())
    with open(os.path.join(latest, "history.edn"), encoding="utf-8") as f:
        return {"label": label, **figures(results, f, ops)}


def report(current):
    """The figures of one run, as markdown."""
    lines = ["## gossip-glomers benchmark", ""]
    lines += [f"* {k}: {v}" for k, v in sorted(current["meta"].items())]
    lines += ["", "| Row | Workload | Metric | Value |", "|---|---|---|--:|"]
    for rid, row in current["rows"].items():
        lines += [f"| {rid} | {row['label']} | {m} | {fmt(v)} |" for m, v in row.items() if m != "label"]
    return "\n".join(lines) + "\n"


def cmd_run(args):
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    meta = machine()
    meta["date"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    meta.update(kv.split("=", 1) for kv in args.meta)
    current = {"meta": meta, "rows": {rid: run_row(rid, out) for rid in ROWS}}
    with open(os.path.join(out, "results.json"), "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2, sort_keys=True)
    text = report(current)
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    return 0


# ── Comparing ───────────────────────────────────────────────────────

# (rows, metric suffix): (percent above the baseline, and at least this much
# above it). Both have to be exceeded. A metric with no entry is recorded and
# shown only. README.md, "Benchmark", has the variance behind these.
BROADCAST = ("3d", "3e")
THRESHOLDS = [
    (tuple(ROWS), "msgs_per_op", (20.0, 0.2)),
    # A broadcast's latency is mostly the simulated network and the gossip
    # interval, so it is steadier from run to run than a sub-millisecond reply.
    (BROADCAST, "median_ms", (35.0, 0.0)),
    (BROADCAST, "p99_ms", (35.0, 0.0)),
    (("5c", "6c"), "median_ms", (50.0, 0.5)),
]
# Availability is over its threshold below this, whatever the baseline.
MIN_AVAILABILITY = 0.99


def limit(rid, metric):
    """The threshold of a row's metric, or None when it is not gated."""
    return next((t for rows, suffix, t in THRESHOLDS if rid in rows and metric.endswith(suffix)), None)


def is_over(rid, metric, current, base):
    if metric == "availability":
        return current < MIN_AVAILABILITY
    if base is None or limit(rid, metric) is None:
        return False
    percent, floor = limit(rid, metric)
    return current - base > floor and current > base * (1 + percent / 100)


def compare(current, baseline):
    """Return (table lines, the `row.metric` ids over their threshold)."""
    cur_rows = current["rows"]
    base_rows = (baseline or {}).get("rows", {})
    lines = ["| Row | Metric | Before | After | Δ | Verdict |", "|---|---|--:|--:|--:|---|"]
    over = []
    for rid in sorted(set(cur_rows) | set(base_rows)):
        c, b = cur_rows.get(rid, {}), base_rows.get(rid, {})
        for metric in [m for m in {**c, **b} if m != "label"]:
            cur, base = c.get(metric), b.get(metric)
            delta = "-" if cur is None or not base else f"{(cur - base) / base * 100:+.0f}%"
            gated = metric == "availability" or limit(rid, metric) is not None
            if cur is None:
                verdict = "**MISSING**" if gated else "-"
            elif is_over(rid, metric, cur, base):
                verdict = "**REGRESSED**"
            elif not gated:
                verdict = "recorded"
            elif base is None and metric != "availability":
                verdict = "new" if baseline else "no baseline"
            else:
                verdict = "ok"
            if verdict in ("**MISSING**", "**REGRESSED**"):
                over.append(f"{rid}.{metric}")
            lines.append(f"| {rid} | {metric} | {fmt(base)} | {fmt(cur)} | {delta} | {verdict} |")
    return lines, over


def confirm_metrics(first, second, baseline):
    """Split what is over in the first measurement by whether the second agrees.

    Returns (confirmed, unconfirmed, merged). `merged` is the next baseline: the
    first measurement, with every unconfirmed metric put back to its baseline
    figure, so a rise that was over once does not become the baseline. A drift
    that stays under the threshold each night does move it."""
    _, over_first = compare(first, baseline)
    _, over_second = compare(second, baseline)
    confirmed = [m for m in over_first if m in over_second]
    unconfirmed = [m for m in over_first if m not in over_second]
    rows = {rid: dict(row) for rid, row in first["rows"].items()}
    for name in unconfirmed:
        rid, metric = name.split(".", 1)
        base = (baseline or {}).get("rows", {}).get(rid, {}).get(metric)
        if base is not None:
            rows.setdefault(rid, {"label": baseline["rows"][rid]["label"]})[metric] = base
    meta = dict(first.get("meta", {}))
    if unconfirmed:
        meta["held_at_baseline"] = ",".join(unconfirmed)
    return confirmed, unconfirmed, {"meta": meta, "rows": rows}


def fmt(x):
    if x is None:
        return "-"
    if abs(x) >= 100:
        return f"{x:.0f}"
    return f"{x:.4f}" if 0.9 < x <= 1 else f"{x:.2f}"


def emit(out, summary):
    text = "\n".join(out) + "\n"
    print(text)
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def described(results):
    meta = (results or {}).get("meta", {})
    return f"`{meta.get('beamtalk', '?')}` ({meta.get('date', '?')}, {meta.get('cores', '?')} × {meta.get('cpu', '?')})"


def cmd_compare(args):
    current = load(args.current)
    baseline = load(args.baseline) if args.baseline else None
    lines, over = compare(current, baseline)
    out = ["## gossip-glomers benchmark, compared with the last passing night", ""]
    if baseline is None:
        out.append("No baseline: only availability is checked, and these figures become the baseline.")
    else:
        out.append(f"Baseline: {described(baseline)}.")
    out += [f"Current: {described(current)}.", ""] + lines + [""]
    if over and args.defer:
        out.append(f"**OVER THE THRESHOLD in the first measurement:** {', '.join(over)}. "
                   "Not failing yet: a second job measures again on a fresh runner.")
    elif over:
        out.append(f"**FAIL:** {', '.join(over)}.")
    else:
        out.append("**PASS**")
    emit(out, args.summary)
    if args.over_out:
        with open(args.over_out, "w", encoding="utf-8") as f:
            f.write("".join(m + "\n" for m in over))
    return 1 if over and not args.defer else 0


def cmd_confirm(args):
    first, second = load(args.first), load(args.current)
    baseline = load(args.baseline) if args.baseline else None
    confirmed, unconfirmed, merged = confirm_metrics(first, second, baseline)
    lines, _ = compare(second, baseline)
    out = ["## gossip-glomers benchmark: second measurement on a fresh runner", "",
           "A metric fails only when it is over its threshold in both measurements.", ""] + lines + [""]
    if unconfirmed:
        out.append(f"**Not confirmed:** {', '.join(unconfirmed)}. They keep their baseline figures.")
    if confirmed:
        out.append(f"**FAIL (confirmed in both measurements):** {', '.join(confirmed)}.")
    else:
        out.append("**PASS**")
    emit(out, args.summary)
    if args.merged_out:
        with open(args.merged_out, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2, sort_keys=True)
    return 1 if confirmed else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--out", default=os.path.join(HERE, "bench-out"))
    pr.add_argument("--meta", nargs="*", default=[])
    pr.set_defaults(fn=cmd_run)
    pc = sub.add_parser("compare")
    pc.add_argument("current")
    pc.add_argument("--baseline")
    pc.add_argument("--summary")
    pc.add_argument("--defer", action="store_true",
                    help="report metrics over their threshold but exit 0 (a second measurement decides)")
    pc.add_argument("--over-out", help="write the metrics over their threshold, one per line")
    pc.set_defaults(fn=cmd_compare)
    pf = sub.add_parser("confirm")
    pf.add_argument("current", help="the second measurement")
    pf.add_argument("--first", required=True, help="results.json of the first measurement")
    pf.add_argument("--baseline")
    pf.add_argument("--summary")
    pf.add_argument("--merged-out", help="write the results to store as the next baseline")
    pf.set_defaults(fn=cmd_confirm)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
