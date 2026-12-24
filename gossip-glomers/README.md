# Gossip Glomers in Beamtalk

[Gossip Glomers](https://fly.io/dist-sys/) is a set of distributed-systems
challenges from Fly.io and Jepsen. Each node of a cluster is a process that
speaks JSON over standard input and output; [Maelstrom](https://github.com/jepsen-io/maelstrom)
starts the nodes, simulates the network between them (latency, partitions),
drives clients against them, and checks the history with Jepsen. This package
is a Beamtalk node for each challenge, on a small node library of its own.

## Results

Every run below ends in Maelstrom's `Everything looks good! ヽ(‘ー`)ノ`, with
the parameters from the challenge's page (see `./run`).

| Challenge | Class | Maelstrom workload | Result |
|---|---|---|---|
| 1. Echo | `Echo` | `echo`, 1 node, 10 s | 45/45 ops ok |
| 2. Unique ID generation | `UniqueIds` | `unique-ids`, 3 nodes, 1000 ops/s, 30 s, partitions, total availability | 26,370/26,370 ids, 0 duplicates, availability 1.0 |
| 3a. Single-node broadcast | `Broadcast` | `broadcast`, 1 node, 10 ops/s, 20 s | 102/102 values read |
| 3b. Multi-node broadcast | `Broadcast` | `broadcast`, 5 nodes, 10 ops/s, 20 s | 105/105 values read everywhere |
| 3c. Fault-tolerant broadcast | `Broadcast` | as 3b, with partitions | 104/104 values read everywhere, none lost |
| 3d. Efficient broadcast I | `Broadcast` (100 ms gossip) | `broadcast`, 25 nodes, 100 ops/s, 100 ms latency, 20 s | see below |
| 3e. Efficient broadcast II | `Broadcast` (400 ms gossip) | as 3d | see below |
| 4. Grow-only counter | `GrowOnlyCounter` | `g-counter`, 3 nodes, 100 ops/s, 20 s, partitions | 1,920/1,920 ops ok; every node's final read 1,256 |
| 5a. Single-node Kafka-style log | `KafkaLog` | `kafka`, 1 node, concurrency 2n, 1,000 ops/s, 20 s | 16,599 ops ok (7,934 sends, 8,396 polls); no lost or reordered messages |
| 5b. Multi-node Kafka-style log | `KafkaLog lin-kv` | `kafka`, 2 nodes, concurrency 2n, 1,000 ops/s, 20 s | 15,285 ops ok (7,255 sends, 7,776 polls); none lost |
| 5c. Efficient Kafka-style log | `KafkaLog` (owned keys) | as 5b | 16,700 ops ok (8,022 sends, 8,392 polls); none lost |
| 6a. Single-node, totally available transactions | `Transactions` | `txn-rw-register`, 1 node, concurrency 2n, 1,000 ops/s, 20 s, read uncommitted, total availability | 16,893/16,893 ok; no anomalies |
| 6b. Totally available, read uncommitted | `Transactions` | as 6a, 2 nodes, partitions | 15,949/15,949 ok; no anomalies |
| 6c. Totally available, read committed | `Transactions` | as 6b, read committed | 17,195/17,195 ok; no anomalies |

The efficiency challenges set targets for servers' messages per operation and
for the latency of a broadcast value becoming visible on every node
("stable latency"):

| | Messages per op | Median latency | Maximum latency |
|---|---:|---:|---:|
| 3d target | < 30 | < 400 ms | < 600 ms |
| 3d, `Broadcast 100` | 5.6 | 191 ms | 359 ms |
| 3e target | < 20 | < 1 s | < 2 s |
| 3e, `Broadcast 400` | 2.0 | 447 ms | 848 ms |

In 3c the stable latencies are long (median 3.8 s, at most 14.8 s) because a
value broadcast on one side of a partition reaches the other side only when it
heals; the checker asks only that nothing is lost.

5c asks for a 5b that sends fewer messages and answers sooner. Latencies are
from invocation to reply, worked out from each run's `history.edn`:

| | Msgs per op (all / between servers) | Send: median, p99 | Poll: median, p99 |
|---|---:|---:|---:|
| 5a, one node | 2.17 / 0 | 0.9 ms, 3.3 ms | 1.0 ms, 4.5 ms |
| 5b, `lin-kv` | 15.6 / 13.5 | 2.2 ms, 12.3 ms | 2.1 ms, 36.6 ms |
| 5c, owned keys | 3.44 / 1.26 | 1.4 ms, 8.0 ms | 1.9 ms, 9.9 ms |

In 5b the worst realtime lag (a poll that misses a message already sent) was
29.9 s for one key. That is allowed. The likely cause: a poll reads at most ten
entries, one `lin-kv` round trip each, so a client that falls behind catches
up only ten messages a poll. 5c's worst lag was 0.

Transactions answer at once from the node's own store, so their latency is
local: a median of 0.9–1.0 ms in 6a, 6b and 6c, with a p99 of 3.6, 8.5 and
6.0 ms. Messages between servers per op were 0, 8.8 and 1.5. That count
depends on how long the nemesis keeps the nodes apart, because a `replicate`
whose outcome is in doubt (a timeout) is sent again until it is
acknowledged.

Machine: 4-core Linux container, OpenJDK 21, Maelstrom 0.2.4, Beamtalk
`0.10.0-edge+d157944`.

## Running it

`beamtalk test` runs the unit tests of the node library and of each node,
with no JVM and no Maelstrom: the tests feed a node lines as Maelstrom would
and read what it writes.

CI also runs every challenge under Maelstrom, as a regression test for this
package and for Beamtalk itself: the `maelstrom` job in
[`ci.yml`](../.github/workflows/ci.yml), on pull requests that touch this
package, on pushes to `main` and daily. It uses `./run` with shorter time
limits and more frequent partitions (the workflow says why). A failed run's
results and node logs are the job's `maelstrom-failures` artifact. Speed and
message counts are the nightly [benchmark](#benchmark)'s business.

To run a challenge under Maelstrom you need a JDK 11 or newer, and Graphviz
and gnuplot for Maelstrom's reports:

```bash
sudo apt-get install -y openjdk-21-jre-headless graphviz gnuplot-nox   # or your system's packages
curl -fsSLO https://github.com/jepsen-io/maelstrom/releases/download/v0.2.4/maelstrom.tar.bz2
tar xjf maelstrom.tar.bz2            # gives maelstrom/maelstrom
export MAELSTROM=$PWD/maelstrom/maelstrom
```

Then, in this directory:

```bash
./run echo
./run unique-ids
./run broadcast-d                    # broadcast-a … broadcast-e for 3a … 3e
./run counter
./run kafka-c                        # kafka-a, kafka-b (lin-kv), kafka-c
./run txn-c                          # txn-a, txn-b, txn-c
./run unique-ids --time-limit 5      # extra arguments go to `maelstrom test`
```

`run` builds the package as an escript (`./gossip_glomers`), unpacks it into
`_build/node`, then runs `maelstrom test` with the challenge's workload and
parameters and `./node` as the binary. `node` starts one node: the unpacked
escript, with the class and its arguments from `GG_CLASS` and
`GG_ARGS`.

Start-up is what limits the 25-node runs (3d, 3e): Maelstrom gives each node
10 s to answer `init`, and they all start at once. `beamtalk run <Class> main:`
would do for a few nodes, but 25 of them each check the build and queue on its
lock. The escript itself decompresses every module a node loads. Time until the
slowest of 25 nodes answered `init`, median of 10 starts on a GitHub
`ubuntu-latest` runner (4 vCPUs), Beamtalk `0.10.0-edge+2e2a0e9`, default VM
settings: 7.9 s for the escript, 5.7 s for `node` (0.43 s and 0.34 s for one
node alone). Most of what is left is the Beamtalk runtime and standard library
loading. Maelstrom keeps
each run's history, logs and graphs under `store/` (`maelstrom serve` shows
them), and each node's standard error, where the node logs, in
`store/latest/node-logs/`.

**Never give a node `+SDio 1`.** With one dirty I/O scheduler the VM can stop
reading standard input while another process writes standard output, and the
node answers nothing more: under Maelstrom, `kafka-b` fails with unseen
messages. [`notes/sdio1_stall.escript`](notes/sdio1_stall.escript) shows it in
plain Erlang, without Beamtalk, on OTP 28.

## Benchmark

The challenges measure what Beamtalk is for: actors, message passing, RPCs
with timeouts, and I/O on standard input and output under load. `bench.py`
tracks four of them over time:

```bash
export MAELSTROM=$PWD/maelstrom/maelstrom    # installed as above
./bench.py run                               # or: just bench. About 3 minutes
```

It writes `bench-out/results.json` and `bench-out/report.md`. To compare two
runs, as the nightly does:

```bash
./bench.py run --out before
./bench.py run --out after                   # with the other Beamtalk on PATH
./bench.py compare after/results.json --baseline before/results.json
```

`just test-bench` tests the parsing and the thresholds, with no Maelstrom.

| Row | `./run` | What it is |
|---|---|---|
| 3d | `broadcast-d` | 25 nodes, 100 ms gossip, 100 ms network latency, 100 ops/s, 20 s |
| 3e | `broadcast-e` | as 3d, 400 ms gossip |
| 5c | `kafka-c` | 2 nodes, 1,000 ops/s, 20 s |
| 6c | `txn-c-steady` | 2 nodes, 1,000 ops/s, 20 s, read committed, **no partition** |

Maelstrom takes no random seed, so the rows fix the rates and durations. 6c
also drops its partition: which one Maelstrom picks is random, and between two
nodes it moved messages per op between servers from 1.5 to 7.4. CI's `txn-c`
still checks 6c under partitions.

Each row records:

- `msgs_per_op` and `server_msgs_per_op` (the challenges' "messages per
  operation" is the second);
- `median_ms`, `p99_ms` and `max_ms`: for 3d and 3e, Maelstrom's stable
  latency (until every node has a value); otherwise invocation to reply,
  from `history.edn`, with `send_` and `poll_` apart in 5c;
- `availability`, the fraction of operations that succeeded.

The results also record the CPU, cores, memory, OS, and the Beamtalk, OTP and
Java versions.

### Nightly run and alerts

[`bench.yml`](../.github/workflows/bench.yml) runs it once a night against
edge Beamtalk, and never on pull requests or `main`. `results.json` is kept as
the `gossip-glomers-bench` artifact (90 days), in the layout of the vs-elixir
nightly in [jamesc/beamtalk](https://github.com/jamesc/beamtalk)
(`{"meta": …, "rows": {id: …}}`). The run's summary shows each figure beside
the last passing night's.

A metric **over its threshold** is measured again on a fresh runner, and the
night fails only if it is over both times. One that was not confirmed keeps its
old baseline figure. The gate catches a step, not a creep: a passing night
becomes the next baseline, so a slowdown that stays under the threshold each
night never alerts. Compare the artifacts over the weeks to see one. A rise
has to pass both the percentage and the floor:

| Metric | Rows | Over when |
|---|---|---|
| `msgs_per_op`, `server_msgs_per_op` | all | 20% and 0.2 above the baseline |
| `median_ms` | 3d, 3e | 35% above |
| `p99_ms` | 3d, 3e | 35% above |
| `median_ms` (5c: `send_` and `poll_`) | 5c, 6c | 50% and 0.5 ms above |
| `availability` | all | below 0.99 |
| `max_ms`; `p99_ms` of 5c and 6c | | never: recorded only |

A run that Maelstrom calls invalid fails the night outright.

### Run-to-run variance

Beamtalk `0.10.0-edge`, 2026-12-24, OTP 29 on three GitHub `ubuntu-24.04`
runners, which got three different CPUs (EPYC 9V74, EPYC 7763, Xeon 6975P-C;
4 cores each), and OTP 28 in six runs on one 4-core container (Xeon 2.3 GHz).
Spread is the range as a percentage of the median.

| Row | Metric | 3 runners | Spread | 6 runs, one machine | Spread |
|---|---|---|--:|---|--:|
| 3d | msgs/op between servers | 5.60–5.70 | 2% | 5.63–5.73 | 2% |
| 3d | median ms | 193–194 | 1% | 193–196 | 2% |
| 3d | p99 / max ms | 268–285 / 340–353 | 6% / 4% | 272–296 / 324–364 | 8% / 12% |
| 3e | msgs/op between servers | 1.98–2.01 | 1% | 1.94–2.08 | 7% |
| 3e | median ms | 468–491 | 5% | 466–526 | 12% |
| 3e | p99 / max ms | 764–866 / 883–893 | 12% / 1% | 832–876 / 891–976 | 5% / 9% |
| 5c | msgs/op, all | 3.43–3.49 | 2% | 3.35–3.47 | 4% |
| 5c | msgs/op between servers | 1.25–1.31 | 5% | 1.15–1.29 | 11% |
| 5c | send median ms | 0.54–0.84 | 46% | 0.66–0.88 | 30% |
| 5c | send p99 / max ms | 3.6–5.6 / 26–34 | 52% / 26% | 3.3–4.5 / 17–56 | 34% / 130% |
| 5c | poll median ms | 0.70–1.05 | 43% | 0.88–1.09 | 23% |
| 5c | poll p99 / max ms | 4.1–6.9 / 171–234 | 59% / 33% | 3.5–6.4 / 101–152 | 64% / 36% |
| 6c | msgs/op between servers | 1.50–1.52 | 1% | 1.50–1.52 | 1% |
| 6c | median ms | 0.31–0.47 | 44% | 0.40–0.59 | 43% |
| 6c | p99 / max ms | 2.7–3.6 / 28–43 | 33% / 43% | 1.9–3.1 / 18–44 | 54% / 85% |

Availability was 0.9995 or more in every row of every run. No run compared
with any other of the same set goes over a threshold. The sub-millisecond
medians of 5c and 6c differ by up to 0.35 ms between runners, which is why
their gate also asks for 0.5 ms. p99 of 5c and 6c varies too much to gate on,
and a maximum is a single operation.

## The node library

```text
reader process ──lines──▶ MaelstromNode (Server) ──forks──▶ a handler per message
  (Console readLine)         routing, msg ids,                 may block on rpc:body:
                             pending RPCs, output
```

- **`MaelstromMessage`** (a `Value`) is one message: `src`, `dest` and a JSON
  `body`, read from and written as one line. Typed accessors (`stringAt:`,
  `integerAt:`, `stringsAt:`) turn the body's JSON values into the types the
  handlers want, and raise on anything else.
- **`MaelstromNode`** (a `Server`) is the node. It answers `init` itself and
  numbers every message it sends. A program registers a handler per message
  type with `handle:with:`, and work to start once the node knows its
  cluster with `afterInit:`; each message runs its handler in a process of
  its own, so a handler may block on an RPC while the node goes on routing
  messages, including the reply that handler waits for. A request of a type
  with no handler gets Maelstrom's `not-supported` error, and a handler that
  raises answers its request with a `crash` error.
- **RPCs are futures on `deferReply`.** `node rpc: dest body: body` parks the
  calling process in the node under the request's `msg_id` and starts a
  timer. The reply with that `in_reply_to` answers it with `Result ok:` and
  the reply's body, or `Result error:` and an `RpcError` for an error reply;
  the timer answers it with `RpcError timeout` (code 0) if nothing comes, and
  a reply that comes after that is dropped. The caller reads as straight-line
  code (`(node rpc: "lin-kv" body: …) match: [...]`), with no callbacks.
- **`RpcError`** is a Maelstrom error: a code and a text, with the codes the
  challenges use named, and `isDefinite` for whether the request may still
  have happened.
- **`LineBuffer`** (an `Actor`) stands in for standard output in tests, and
  lets a test wait for the lines a handler writes a little later.

A challenge is an `Object` subclass with `setUp:`, which registers its
handlers on a node, and `main:`, which serves standard input with them:

```beamtalk
out := LineBuffer spawn
node := Echo setUp: (MaelstromNode writingTo: out)
node receive: (Cluster init: "n1" of: #("n1"))   // => nil
node receive: (Cluster from: "c1" to: "n1" body: #{"type" => "echo", "msg_id" => 2, "echo" => "hi"})   // => nil
(out await: 2) size                               // => 2
```

`Cluster` writes the lines Maelstrom would send, for tests and examples.

### Unique IDs

An id is the node's id and the node's next `msg_id`, which it hands out once:
`"n1-7"`. Node ids are unique, so ids are unique across the cluster with no
messages between nodes, and every node keeps answering through a partition.

### Broadcast

A node keeps the values it has seen in a `BroadcastState` actor and answers
`broadcast` and `read` from it straight away; the values spread by gossip.

- **Topology: a star.** Whatever `topology` Maelstrom suggests, the first node
  is the hub and every other node's only neighbour. Every value is two hops
  from every node, and each round costs at most one gossip per leaf in each
  direction. (Maelstrom's suggested grid is 4–8 hops across 25 nodes.)
- **Gossip in rounds.** A timer (`Timer every:do:`, started by `afterInit:`)
  sends each neighbour, as one `gossip` RPC, every value it is not known to
  have: neither acknowledged by it, nor received from it, nor already on its
  way to it. A round costs messages only towards neighbours that lack
  something, and a value is batched with everything else new that round, so
  the cost per broadcast falls as the rate rises.
- **Acknowledgements carry fault tolerance.** A gossip that is not
  acknowledged within a second (a partition, a lost message) leaves its
  values unknown to that neighbour, so a later round sends them again. No
  separate retry logic: the next round is the retry.
- **The interval is the trade-off.** At 100 ms (3d) a value is visible
  everywhere in about two latencies plus two half-rounds; at 400 ms (3e)
  rounds carry more values each, for fewer messages and later delivery.
  `./run` passes the interval as the node's argument (`Broadcast 400`).

Each gossip RPC runs in its own process and blocks on its reply, while the
`BroadcastState` actor serialises the bookkeeping; the round itself is three
lines of straight-line code.

### Grow-only counter

Maelstrom's `seq-kv` holds the counter, and `KvStore` is its client (`read:`,
`write:value:`, `cas:from:to:create:`, each an RPC answering a `Result`).

- **One key per node.** A node keeps the sum of the deltas added to it under
  its own id, in a `CounterShard` actor, and a read sums every node's key. Each
  key has one writer, so nothing ever needs a compare-and-set or a retry on
  conflict: it is a G-counter with `seq-kv` as the replication.
- **Writes in order.** The shard is an actor, so its writes go out one at a
  time: a later total is never overwritten by an earlier one, and a write that
  fails is simply sent again (writing a total twice does no harm). `add_ok`
  goes back once `seq-kv` holds the new total.
- **A write before each read.** `seq-kv` may answer a read from a past state,
  but a client never sees the store go back past one of its own writes, and a
  write takes effect in the present. So a read first writes a fresh value to a
  key of the node's own (`sync-n1`). Without that, a run ended with final
  reads of 1,316, 1,316 and 1,315, and Maelstrom failed it.

### Kafka-style log

`KafkaLog` answers `send`, `poll`, `commit_offsets` and
`list_committed_offsets` the same way on every backend. Each backend speaks
`LogBackend` (`append:to:`, `poll:`, `commit:`, `committed:`), and the node's
argument picks one:

- **`LocalLog`**, an actor holding each key's messages and committed offset.
  Offsets come from one actor, one message at a time, so they are dense and
  never handed out twice. On one node this is all of 5a.
- **`LinKvLog`** (5b) keeps everything in `lin-kv`. A send reads the key's
  counter `next-<key>` and compare-and-sets it one higher. On a precondition
  failure it reads again, so two nodes never get the same offset. Then it
  writes the message to `entry-<key>-<offset>`. A poll reads entries from its
  offset until one is missing. An offset that is taken but not yet written
  ends the poll, so a poll never skips one. The flip side: an offset taken
  and never written, after a compare-and-set that timed out or a handler
  that died, stalls that key's polls for good. The `kafka` workload causes
  neither; a tombstone write would fix it. A commit compare-and-sets
  `committed-<key>` upwards only.
- **`OwnedLog`** (5c) gives every key one owner, picked by hashing the key over
  the node ids. The owner keeps that key in its `LocalLog`, and any other node
  forwards the request, with just that owner's keys, as the same message
  type. A poll or commit that spans owners is split up and the replies are
  merged. A send costs at most one round trip between servers, and none when
  the client picked the owner. Nothing is in `lin-kv`, so a crashed node
  would lose its keys. Maelstrom's `kafka` workload crashes clients, not
  nodes.

### Transactions

Total availability means a node must answer through any partition, so it
cannot wait for any other node. Each node keeps every register in a
`TxnStore` actor, runs a transaction there and answers at once. Then it
sends the transaction's writes, as one `replicate` message, to every other
node. A `replicate` whose outcome is in doubt is sent again after 100 ms,
until that node acknowledges it. That covers a timeout (no acknowledgement
within a second) and a `crash` error. A definite error reply means the
other node cannot apply it, so it is logged and dropped rather than sent
again.

- **Atomic.** A transaction, local or replicated, runs inside the store
  actor, so nothing sees it half done. That rules out intermediate reads
  (G1b), and nothing ever aborts (G1a).
- **One order for every key.** Each transaction gets a stamp,
  `clock * 100 + site`, from a Lamport clock. A key keeps the write with the
  highest stamp, whatever order writes arrive in, so every node agrees on
  each key's order of writes.
- **Dependencies go forwards.** Applying a replicated transaction moves the
  clock past its stamp. So a transaction that read or overwrote another's
  write gets a higher stamp than that write. Every write-write and
  write-read dependency goes from a lower stamp to a higher one, so no cycle
  of them can form: no dirty writes (G0, 6a/6b) and no G1c (6c).
- **Replicating is idempotent.** A `replicate` applied twice changes
  nothing, so it is safe to send one again whenever an acknowledgement is
  lost.

## Language gaps found

Two problems shaped the node's I/O and API. Each was reported upstream with a
reproduction, and the node works around it:

- **BT-6643.** While a process waits reading `/dev/stdin` as a file
  (`File open:do:` and `lines`), loading a class that is not loaded yet waits
  too, and so does raising an error. So a forked process reads with
  `Console readLine`, which does not have this problem.
- **BT-6640.** A user-defined `on:do:` is compiled as `Block>>on:do:` (the
  exception handler) whatever its receiver, so `node on: "echo" do: [...]` ran
  the "handler" block with an error. The method is `handle:with:` instead.

Also reported:

- **BT-6644.** Reading a field a class does not have (`self.msgId`, meant as
  the send `self msgId`) compiles, even with `--warnings-as-errors`, and fails
  only at run time.
- **BT-6642**, since found not to reproduce. I had thought `Console
  printLine:` waited behind a `Console readLine` in another process. It was
  most likely BT-6643 seen from another angle. The node writes with `Console
  printLine:`. It used to write through a file handle on `/dev/stdout`, which
  Beamtalk now refuses: file handles are for regular files only.

Smaller rough edges, each worked around in the code:

- `Integer max:` and `min:` are typed as answering `Number`, so an `Integer`
  result needs an explicit comparison (`LocalLog entriesOf:from:`).
- `Block>>repeat` is typed `-> Nil`, so a loop that answers a value is
  written as recursion (`LinKvLog takeOffsetOf:`).
- A `when:` guard that sends a message fails in code generation with an
  error that gives only a byte offset. It is rewritten as a match plus
  `ifTrue:`.
- A `Value` method may not answer `Nil` unless it takes a block, so the log
  backends' `commit:` answers the offsets it was given.
- JSON arrives as `JsonValue`, a union, and must be narrowed with `match:`
  before use. `JsonShape` gathers those narrowings in one place.
