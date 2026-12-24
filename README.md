# Beamtalk examples

Larger programs written in [Beamtalk](https://github.com/jamesc/beamtalk). Each
directory is its own package, built and tested the way anyone outside the
Beamtalk repository would: the published toolchain, a `beamtalk.toml` that names
the Beamtalk version it needs, and dependencies fetched from the
[package registry](https://github.com/jamesc/beamtalk-registry) and pinned in a
`beamtalk.lock`.

| Package | What it is |
|---|---|
| [`mal/`](mal/) | [MAL ("Make a Lisp")](https://github.com/kanaka/mal): a Clojure-like Lisp in eleven steps, passing every upstream step test |
| [`lox/`](lox/) | Lox, the language of [Crafting Interpreters](https://craftinginterpreters.com): a tree-walking interpreter and a bytecode virtual machine that pass the book's test suite |
| [`conduit/`](conduit/) | The [RealWorld](https://github.com/gothinkster/realworld) "Conduit" blogging API on the Beamtalk HTTP stack |
| [`benchmarks-game/`](benchmarks-game/) | The ten [Benchmarks Game](https://benchmarksgame-team.pages.debian.net/benchmarksgame/) programs, timed against Erlang |
| [`gossip-glomers/`](gossip-glomers/) | The Fly.io/Jepsen [Gossip Glomers](https://fly.io/dist-sys/) distributed-systems challenges, checked by Maelstrom |

The small examples that teach the language (a bank account, a chat room, OTP
supervision trees, the SICP exercises, ...) stay in the main repository under
[`examples/`](https://github.com/jamesc/beamtalk/tree/main/examples).

## Running one

Install Beamtalk. These packages follow Beamtalk's `main` branch and use its
newest features, so install the edge build (built from `main`):

```bash
curl -fsSL https://beamtalk.dev/install.sh | sh -s -- --edge
```

Then, in a package directory:

```bash
cd mal
beamtalk build
beamtalk test        # or: just ci  (format check, lint, build, test)
```

Each package's README says how to run it.

## Versions

- **Beamtalk:** each `beamtalk.toml` sets `min-beamtalk`, the oldest toolchain
  the package supports. CI tests every package against the latest edge build,
  so a change in Beamtalk that breaks one shows up the next day.
- **Dependencies:** exact versions in `beamtalk.lock` (only Conduit has any:
  `http` and what it pulls in). Update them with `beamtalk deps update`.

## CI and the acceptance gate

[`ci.yml`](.github/workflows/ci.yml) builds and tests every package with
`--warnings-as-errors` on each push and pull request, and once a day, against
the latest edge toolchain. It also runs the
[Gossip Glomers](gossip-glomers/) challenges under Maelstrom.
[`bench.yml`](.github/workflows/bench.yml) runs their
[benchmark](gossip-glomers/README.md#benchmark) once a night. The Beamtalk acceptance gate
([beamtalk-uat](https://github.com/jamesc/beamtalk-uat)) also runs these
packages as a downstream canary (J9), against whatever toolchain the gate tests,
so a regression turns the gate red and files a bug.

## Adding an example

Create it with `beamtalk new <name>` in the repository root, so it gets the
standard layout. CI picks up every top-level directory with a `beamtalk.toml`
on its own. Keep it self-contained: its own README, tests that
`beamtalk test` runs, and dependencies only from the registry.

## History

These packages were developed in `examples/` of
[jamesc/beamtalk](https://github.com/jamesc/beamtalk) and moved here at commit
[`b1c9bab`](https://github.com/jamesc/beamtalk/commit/b1c9babd42813aeac7e333e03d8bed0a632f3b30).
Their earlier history is there.

## License

Apache-2.0, see [LICENSE](LICENSE).
