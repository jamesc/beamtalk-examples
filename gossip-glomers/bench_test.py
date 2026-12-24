#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Tests of bench.py's parsing and gate: `python3 -m unittest bench_test`.

They need no JVM, Maelstrom or Beamtalk.
"""
import unittest

import bench

RESULTS = """
{:perf {:valid? true},
 :availability {:valid? true, :ok-fraction 0.999},
 :net {:all {:msgs-per-op 7.5}, :servers {:msgs-per-op 5.5}, :valid? true},
 :workload {:valid? true, :anomalies nil, :bad-error-types (),
            :never-read #{}, :stable-latencies {0 0, 0.5 190, 0.99 280, 1 320}},
 :valid? true}
"""

# Times are in nanoseconds.
HISTORY = """
{:index 0, :time 1000000, :type :info, :process :nemesis, :f :start-partition, :value :one}
{:index 1, :time 1000000, :type :invoke, :process 0, :f :send, :value [[:send "9" 1]]}
{:index 2, :time 2000000, :type :invoke, :process 1, :f :poll, :value [[:poll]]}
{:index 3, :time 3000000, :type :ok, :process 0, :f :send, :value [[:send "9" [0 1]]]}
{:index 4, :time 9000000, :type :ok, :process 1, :f :poll, :value [[:poll {"9" [[0 1]]}]]}
{:index 5, :time 9500000, :type :invoke, :process 0, :f :send, :value [[:send "9" 2]]}
{:index 6, :time 99000000, :type :info, :process 0, :f :send, :value [[:send "9" 2]]}
"""


def results(**metrics):
    row = {"label": "Broadcast", "msgs_per_op": 5.0, "server_msgs_per_op": 2.0,
           "availability": 1.0, "median_ms": 100, "p99_ms": 200, "max_ms": 300}
    row.update(metrics)
    return {"meta": {}, "rows": {"3d": row}}


class FiguresTest(unittest.TestCase):
    def test_a_broadcast_is_timed_by_its_stable_latencies(self):
        row = bench.figures(bench.read_edn(RESULTS), [], ())
        self.assertEqual(row, {"msgs_per_op": 7.5, "server_msgs_per_op": 5.5, "availability": 0.999,
                               "median_ms": 190, "p99_ms": 280, "max_ms": 320})

    def test_other_rows_time_each_ok_op_from_the_history(self):
        row = bench.figures(bench.read_edn(RESULTS), iter(HISTORY.splitlines()), ("send", "poll"))
        self.assertEqual((row["send_median_ms"], row["send_max_ms"]), (2.0, 2.0))
        self.assertEqual((row["poll_median_ms"], row["poll_max_ms"]), (7.0, 7.0))

    def test_a_history_without_the_op_is_an_error(self):
        with self.assertRaises(ValueError):
            bench.figures(bench.read_edn(RESULTS), HISTORY.splitlines(), ("txn",))

    def test_percentile_is_nearest_rank(self):
        ordered = list(range(1, 101))
        self.assertEqual(bench.percentile(ordered, 0.5), 50)
        self.assertEqual(bench.percentile(ordered, 0.99), 99)
        self.assertEqual(bench.percentile([4], 0.99), 4)


class CompareTest(unittest.TestCase):
    def over(self, **metrics):
        return bench.compare(results(**metrics), results())[1]

    def test_the_same_figures_pass(self):
        self.assertEqual(self.over(), [])

    def test_more_messages_are_over(self):
        self.assertEqual(self.over(msgs_per_op=6.5, server_msgs_per_op=2.6),
                         ["3d.msgs_per_op", "3d.server_msgs_per_op"])

    def test_a_small_absolute_rise_is_not_over(self):
        # +50%, but by less than the 0.2 messages per op the gate also asks for.
        low = results(server_msgs_per_op=0.2)
        self.assertEqual(bench.compare(results(server_msgs_per_op=0.3), low)[1], [])

    def test_a_slower_median_is_over(self):
        self.assertEqual(self.over(median_ms=136), ["3d.median_ms"])
        self.assertEqual(self.over(median_ms=134), [])

    def test_a_slower_broadcast_p99_is_over_and_max_is_recorded_only(self):
        self.assertEqual(self.over(p99_ms=2000, max_ms=3000), ["3d.p99_ms"])

    def test_kafka_and_txn_gate_medians_above_a_floor_and_not_p99(self):
        def rows(**metrics):
            return {"rows": {"5c": {"label": "Kafka", **metrics}}}

        base = rows(send_median_ms=0.7, send_p99_ms=4.0)
        self.assertEqual(bench.compare(rows(send_median_ms=1.15, send_p99_ms=40.0), base)[1], [])
        self.assertEqual(bench.compare(rows(send_median_ms=1.3, send_p99_ms=4.0), base)[1], ["5c.send_median_ms"])

    def test_low_availability_is_over_even_without_a_baseline(self):
        self.assertEqual(bench.compare(results(availability=0.98), None)[1], ["3d.availability"])

    def test_a_missing_gated_metric_is_over(self):
        current = results()
        del current["rows"]["3d"]["median_ms"]
        self.assertEqual(bench.compare(current, results())[1], ["3d.median_ms"])


class ConfirmTest(unittest.TestCase):
    def test_only_what_is_over_twice_fails_and_the_rest_keeps_its_baseline(self):
        first = results(median_ms=200, msgs_per_op=7.0, p99_ms=250)
        second = results(median_ms=200)
        confirmed, unconfirmed, merged = bench.confirm_metrics(first, second, results())
        self.assertEqual((confirmed, unconfirmed), (["3d.median_ms"], ["3d.msgs_per_op"]))
        self.assertEqual(merged["rows"]["3d"]["msgs_per_op"], 5.0)
        self.assertEqual(merged["rows"]["3d"]["p99_ms"], 250)
        self.assertEqual(merged["meta"]["held_at_baseline"], "3d.msgs_per_op")


if __name__ == "__main__":
    unittest.main()
