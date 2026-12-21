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
| binary-trees | 20 | 1.00s | 9.38s | 0.45s | 4.01s | 2.2x | 2.3x | 9.4x | 9.0x |
| fannkuch-redux | 11 | 2.78s | 44.46s | 0.56s | 6.16s | 5.0x | 7.2x | 16.0x | 11.0x |
| fasta | 1,000,000 | 1.95s | 3.09s | 0.91s | 2.01s | 2.2x | 1.5x | 1.6x | 2.2x |
| k-nucleotide | 250,000 | 1.69s | 3.25s | 0.26s | 0.62s | 6.6x | 5.2x | 1.9x | 2.4x |
| mandelbrot | 2,000 | 0.33s | 5.08s | 0.15s | 1.50s | 2.3x | 3.4x | 15.3x | 10.2x |
| n-body | 1,000,000 | 9.32s | 11.36s | 0.57s | 0.65s | 16.4x | 17.5x | 1.2x | 1.1x |
| pidigits | 10,000 | 1.35s | 1.49s | 1.26s | 1.74s | 1.1x | 0.9x | 1.1x | 1.4x |
| regex-redux | 500,000 | 0.86s | 1.57s | 0.48s | 1.16s | 1.8x | 1.4x | 1.8x | 2.4x |
| reverse-complement | 250,000 | 0.59s | 0.85s | 0.16s | 0.25s | 3.8x | 3.4x | 1.4x | 1.6x |
| spectral-norm | 2,000 | 5.70s | 7.84s | 1.72s | 2.37s | 3.3x | 3.3x | 1.4x | 1.4x |

**Element types (ADR 0166, BT-6610).** The ports now declare what their lists hold
(`List(Body)` in n-body, `List(Tuple)` in fasta, `List(Integer)`, `List(String)` and
typed return types elsewhere), so sends on list elements compile to guarded direct
calls instead of `beamtalk_primitive:send`. The dynamic-site report
(`BEAMTALK_CODEGEN_DIAGNOSTICS=1 beamtalk build --optimize`) went from 52 dynamic
sends to 11, all of them builtin selectors on `String`/`Boolean`. Before and after,
measured back to back on the earlier 4-core Xeon, before the ports were parallel
(`--runs 2`, `--optimize`):

| Program | Before | After |
|---|---|---|
| n-body | 27.57s (20.4x) | 12.12s (9.0x) |
| fasta | 6.70s (3.0x) | 5.09s (2.3x) |
| the other eight | within about ±15% either way (run-to-run noise on that shared machine) | |

"Speed-up" is the one-core time over the all-cores time. The sequential programs
(fasta, n-body, pidigits, spectral-norm) still gain 1.1-2.2x from more
schedulers, because garbage collection, I/O and the VM's own housekeeping then
run beside the program instead of taking turns with it. A single run of these
small Erlang times moves by tens of percent, so read the ratios as rough.

For k-nucleotide, regex-redux and reverse-complement the input is the N of
`fasta N`, whose output the program reads from stdin.

**These are not the Game's input sizes.** Those are 21 (binary-trees), 12
(fannkuch-redux), 25,000,000 (fasta, k-nucleotide, reverse-complement), 16,000
(mandelbrot), 50,000,000 (n-body), 10,000 (pidigits, the one size that is the
same), 5,000,000 (regex-redux) and 5,500 (spectral-norm). At the Game's sizes the
ports that are 10–20x slower than Erlang would run for tens of minutes to hours, so
the table uses sizes that finish in 2–20 s. `bench/bench.py --scale game` runs the
Game's own sizes.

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
  as a list of pieces and joined once with `String fromIolist:` (see hot spot 1).

## Hot spots

Every program that was more than 3x slower than Erlang in an earlier, single-core
run of the table was profiled with `tprof` (call time) on a small input; the top finding of each is below. They were
filed as BT-6580, BT-6581 and BT-6582. BT-6580 and BT-6581 are fixed in
Beamtalk 0.10.0-dev (`0ace9d71f`), the build the table above uses. BT-6582 became
ADR 0166 (epic BT-6605), of which only the first part, BT-6606, is in that build.
The figures below are from before those fixes, and the programs have not been
profiled again since.

1. **`++` on a String in a loop is quadratic** (BT-6580). String `++` compiles to
   `iolist_to_binary([A, B])`, which copies the accumulator each time, so a loop
   that appends is O(n²): 80,000 appends of ten bytes take 807 ms, against 6 ms to
   gather them in a list and join once. A first version of reverse-complement that
   read stdin this way spent 74% of its time in `iolist_to_binary/1`: 8.4 s to read
   2.5 MB, and about 14 s overall against 2 s now. **Fixed** (BT-6580): `++` now
   builds one binary, and 80,000 appends of ten bytes take a few milliseconds.
2. **Class-side self-sends pay a shadow-flag check on every call** (BT-6582) (binary-trees,
   mandelbrot, spectral-norm). `beamtalk_class_shadow_flags:body_route/2`,
   `direct_call_ok/2` and `shadow_free/2`, `beamtalk_class_dispatch:class_self_direct_ok/4`
   and `persistent_term:get/2` take about 45% of binary-trees (6.4 million
   `self bottomUp:` / `self check:` sends) and about 25% of spectral-norm.
   **Partly addressed** by BT-6606 (one read per class self-send); the rest is in
   epic BT-6605.
3. **Sends to values of unknown class are not dispatched directly** (BT-6582) (fasta,
   k-nucleotide, fannkuch-redux). `Tuple at:`, `List first` / `rest` / `take:` and
   `Dictionary at:put:` / `at:ifAbsent:` on a block parameter or an `at:` result go
   through `beamtalk_primitive:send`, `module_for_value` and the class's
   `dispatch/3`: roughly a quarter to a third of fasta and of k-nucleotide.
   **Partly addressed** by BT-6610 (element types: dynamic sends 52 → 11); the rest
   is ADR 0166 (epic BT-6605).
4. **Value accessors were dynamic sends in n-body** (BT-6582). `o x`, `o mass` inside
   `bodies do: [:o | ...]` cost `beamtalk_primitive:send`,
   `beamtalk_class_derived_cache:generation/0`, `persistent_term:get/2` and
   `atomics:get/2` each time: about 25% of the run, on top of the arithmetic.
   **Fixed** by BT-6610 (`List(Body)`; see Timings).
5. **`whileTrue:` with `and:` in the condition runs the `and:` block as a closure,
   and the loop threads its locals through `maps:put/3`** (BT-6581) (mandelbrot): 2.2 million
   closure calls and 575,000 map updates for 90,000 pixels, 70% of the run.
   **Fixed** (BT-6581).
6. **`String size` is O(n)** (it counts grapheme clusters), so
   `[offset < s size] whileTrue: [...]` is quadratic. That is the documented
   Unicode behaviour, not a bug, so hoist `size` out of loops. Doing that took 88%
   off reverse-complement. `part:size:` on a String is O(1), which k-nucleotide
   relies on.

fannkuch-redux (7.2x on one core) is dominated by `take:` / `drop:` on lists
(`lists:sublist/2`, 17%) and the list dispatch of hot spot 3; the Game's Erlang
program flips with pattern matching on the first twelve list elements and an
unrolled `flip/2`, which the Beamtalk port has no equivalent of.
Spectral-norm (2.0x on the earlier machine, 3.3x here), regex-redux (1.4x on one
core; 62% of it is the native `re` module) and pidigits (0.9x on one core, so
faster than the Game's Erlang program; not investigated) were within 3x at the
time and were not profiled.

## Gotchas found while porting

- `//` starts a comment, so integer division is `div:` (`scaled div: unit`).
- `Console print:` writes text. Mandelbrot's bitmap is raw bytes, so its `main:`
  goes out through `file:write/2`, the one FFI call in the package.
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
