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
| 1. Echo | `Echo` | `echo`, 1 node, 10 s | 52/52 ops ok |
| 2. Unique ID generation | `UniqueIds` | `unique-ids`, 3 nodes, 1000 ops/s, 30 s, partitions, total availability | 26,652/26,652 ids, 0 duplicates, availability 1.0 |

The other challenges (broadcast, grow-only counter, Kafka-style log,
transactions) come in later changes.

Machine: 4-core Linux container, OpenJDK 21, Maelstrom 0.2.4, Beamtalk
`0.10.0-edge+d157944`.

## Running it

`beamtalk test` runs the unit tests of the node library and of each node,
with no JVM and no Maelstrom: the tests feed a node lines as Maelstrom would
and read what it writes. That is all CI runs.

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
./run unique-ids --time-limit 5      # extra arguments go to `maelstrom test`
```

`run` builds the package, then runs `maelstrom test` with the challenge's
workload and parameters and `./node` as the binary. `node` starts one node:
`beamtalk run <Class> main:`, the class named by `GG_CLASS`. Maelstrom keeps
each run's history, logs and graphs under `store/` (`maelstrom serve` shows
them), and each node's standard error, where the node logs, in
`store/latest/node-logs/`.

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
  type with `handle:with:`; each message runs its handler in a process of its
  own, so a handler may block on an RPC while the node goes on routing
  messages, including the reply that handler waits for. A message of a type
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

## Language gaps found

Three problems shaped the node's I/O and API. Each was reported upstream with
a reproduction, and the node works around it:

- While one process waits in `Console readLine`, `Console printLine:` from
  every other process waits too. A node must answer while its next line has
  yet to come, so the node writes standard output through a file handle on
  `/dev/stdout`, not `Console`.
- While a process waits reading `/dev/stdin` as a file (`File open:do:` and
  `lines`), loading a class that is not loaded yet waits too, and so does
  raising an error. So the reader uses `Console readLine`, which does not
  have this problem.
- A user-defined `on:do:` is compiled as `Block>>on:do:` (the exception
  handler) whatever its receiver, so `node on: "echo" do: [...]` ran the
  "handler" block with an error. The method is `handle:with:` instead.

Also reported: reading a field a class does not have (`self.msgId`, meant as
the send `self msgId`) compiles, even with `--warnings-as-errors`, and fails
only at run time.
