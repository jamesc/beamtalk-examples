# The Benchmarks Game in Beamtalk

The ten programs of the [Computer Language Benchmarks
Game](https://benchmarksgame-team.pages.debian.net/benchmarksgame/), written
idiomatically in Beamtalk (no FFI for the work itself) and timed next to the
Game's published Erlang programs, on the same VM and machine. (The Game's current
site has no Elixir programs, so there is no Elixir comparison.)

Each program is a class with `report:`, which answers the program's whole output,
and `main:`, which prints it:

```bash
cd benchmarks-game
beamtalk run BinaryTrees main: 16
beamtalk run Fasta main: 1000 | beamtalk run Revcomp main:    # stdin programs read FASTA
```

## Correctness

`beamtalk test` runs every program at the Game's small input and compares its
output with the Game's published expected output (`.../download/<name>-output.txt`),
byte for byte, or by md5 where the output is large or binary (fasta, mandelbrot,
reverse-complement). That is all CI runs; the timing runs below are not in CI.

k-nucleotide, regex-redux and reverse-complement take the output of `fasta 1000`
as their small input, as the Game does. Regex-redux counts and rewrites only the
last two sections and carries the first over untouched, because the Game's Erlang
program does, and its expected output is built that way.

## Timings

Machine: Apple M5 Max, 18 cores, macOS (Darwin 25.6), OTP 28,
Beamtalk 0.10.0-dev (`0ace9d71f`). Beamtalk is built and run with `--optimize`
(release-speed code, as the Erlang programs are; the default dev profile is
slower). Each time is the wall clock of one OS process with its output discarded,
minus the wall clock of a program that does nothing, started the same way (VM
start-up and loading the code: 0.43 s Beamtalk, 0.09 s Erlang), best of three
runs. Every program runs twice per language: on all cores, and on one
(`ERL_FLAGS="+S 1"`, a single scheduler). Run it yourself with `just bench`
(about ten minutes) or `just bench smoke` (under a minute).

| Program | Input | Beamtalk | Beamtalk 1 core | Erlang | Erlang 1 core | Beamtalk / Erlang | Beamtalk / Erlang, 1 core | Beamtalk speed-up | Erlang speed-up |
|---|---|---|---|---|---|---|---|---|---|
| binary-trees | 20 | 0.99s | 9.29s | 0.44s | 4.12s | 2.3x | 2.3x | 9.4x | 9.4x |
| fannkuch-redux | 11 | 2.77s | 44.21s | 0.58s | 6.17s | 4.8x | 7.2x | 16.0x | 10.7x |
| fasta | 1,000,000 | 1.54s | 2.44s | 0.92s | 2.02s | 1.7x | 1.2x | 1.6x | 2.2x |
| k-nucleotide | 250,000 | 1.71s | 3.27s | 0.26s | 0.62s | 6.5x | 5.2x | 1.9x | 2.4x |
| mandelbrot | 2,000 | 0.34s | 5.04s | 0.14s | 1.50s | 2.4x | 3.4x | 14.8x | 10.4x |
| n-body | 1,000,000 | 4.14s | 5.21s | 0.57s | 0.65s | 7.2x | 8.0x | 1.3x | 1.1x |
| pidigits | 10,000 | 1.38s | 1.50s | 1.71s | 1.75s | 0.8x | 0.9x | 1.1x | 1.0x |
| regex-redux | 500,000 | 0.86s | 1.59s | 0.51s | 1.16s | 1.7x | 1.4x | 1.8x | 2.3x |
| reverse-complement | 250,000 | 0.59s | 0.84s | 0.16s | 0.25s | 3.8x | 3.4x | 1.4x | 1.6x |
| spectral-norm | 2,000 | 5.74s | 8.16s | 1.71s | 2.34s | 3.3x | 3.5x | 1.4x | 1.4x |

"Speed-up" is the one-core time over the all-cores time. The sequential programs
(fasta, n-body, pidigits, spectral-norm) still gain 1.0-2.2x from more
schedulers, because garbage collection, I/O and the VM's own housekeeping then
run beside the program instead of taking turns with it. A single run of these
small Erlang times moves by tens of percent, so read the ratios as rough.

For k-nucleotide, regex-redux and reverse-complement the input is the N of
`fasta N`, whose output the program reads from stdin.

**These are not the Game's input sizes.** Those are 21 (binary-trees), 12
(fannkuch-redux), 25,000,000 (fasta, k-nucleotide, reverse-complement), 16,000
(mandelbrot), 50,000,000 (n-body), 10,000 (pidigits, the one size that is the
same), 5,000,000 (regex-redux) and 5,500 (spectral-norm). The table uses smaller
sizes so that a full run, with every program timed on all cores and on one, stays
short: each Beamtalk program here takes under 6 s on all cores and at most 44 s on
one (fannkuch-redux). `bench/bench.py --scale game` runs the Game's own sizes.

Reading the ratios:

- **Both sides use every core where the Game's Erlang program does.**
  binary-trees (one process per depth), fannkuch-redux (n runs of (n - 1)!
  permutations), k-nucleotide (one process per count), mandelbrot (one per row),
  regex-redux (one per pattern, plus the rewrites) and reverse-complement (one per
  section) fan out with `Parallel all:`, split the way the Erlang programs split
  them. The "1 core" columns compare the two on a single scheduler.
- Ports are written the way a Beamtalk programmer would: immutable `Value`
  bodies in n-body, `Array` vectors in spectral-norm, a `Dictionary` of counts in
  k-nucleotide, and arbitrary-precision `Integer`s in pidigits. Output is built
  as a list of pieces and joined once with `String fromIolist:`.

## Hot spots

Every program that was more than 3x slower than Erlang in an earlier, single-core
run of the table was profiled with `tprof` (call time) on a small input. The findings
still open are below; the figures are from that profiling.

1. **Class-side self-sends pay a shadow-flag check on every call** (binary-trees,
   mandelbrot, spectral-norm). `beamtalk_class_shadow_flags:body_route/2`,
   `direct_call_ok/2` and `shadow_free/2`, `beamtalk_class_dispatch:class_self_direct_ok/4`
   and `persistent_term:get/2` take about 45% of binary-trees (6.4 million
   `self bottomUp:` / `self check:` sends) and about 25% of spectral-norm. Partly
   addressed; the rest is ADR 0166 (epic BT-6605).
2. **Sends to values of unknown class are not dispatched directly** (fasta,
   k-nucleotide, fannkuch-redux). `Tuple at:`, `List first` / `rest` / `take:` and
   `Dictionary at:put:` / `at:ifAbsent:` on a block parameter or an `at:` result go
   through `beamtalk_primitive:send`, `module_for_value` and the class's
   `dispatch/3`: roughly a quarter to a third of fasta and of k-nucleotide. The ports
   declare element types where they can; the rest is ADR 0166 (epic BT-6605).
3. **`String size` is O(n)** (it counts grapheme clusters), so
   `[offset < s size] whileTrue: [...]` is quadratic. That is the documented
   Unicode behaviour, not a bug, so hoist `size` out of loops. Doing that took 88%
   off reverse-complement. `part:size:` on a String is O(1), which k-nucleotide
   relies on.

fannkuch-redux (7.2x on one core) is dominated by `take:` / `drop:` on lists
(`lists:sublist/2`, 17%) and the list dispatch of hot spot 2; the Game's Erlang
program flips with pattern matching on the first twelve list elements and an
unrolled `flip/2`, which the Beamtalk port has no equivalent of.
n-body (8.0x on one core) and spectral-norm (3.5x on one core) have not been
profiled with the current toolchain. Regex-redux (1.4x on one core;
62% of it is the native `re` module) and pidigits (0.9x on one core, so faster than
the Game's Erlang program) are within 3x and were not profiled.

## Gotchas found while porting

- `//` starts a comment, so integer division is `div:` (`scaled div: unit`).
- A `Binary` and a `String` with the same bytes are not `=:=` and are different
  `Dictionary` keys. `part:size:` answers a Binary, so k-nucleotide converts each
  key with `asStringUnchecked`.
- Floats have no fixed-decimals printer, so `Fixed` writes `%.9f` and `%.3f`
  by scaling to an integer.
- `max:` and `min:` answer `Number`, which the checker will not pass as an
  `Integer`, so the ports compare and pick with `ifTrue:ifFalse:`.

## Layout

See [`AGENTS.md`](AGENTS.md). In short: `src/` has one class per program plus a
few helpers, `test/` the BUnit tests, `bench/bench.py` the timing script, and
`reference/` the Game's Erlang programs.
