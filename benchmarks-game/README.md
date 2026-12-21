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

Machine: Intel Xeon (virtualised), 4 cores, Linux 6.18, OTP 28,
Beamtalk 0.10.0 (edge). Beamtalk is built and run with `--optimize` (release-speed
code, as the Erlang programs are; the default dev profile is slower). Each time is the wall clock of one OS process with its
output discarded, minus the wall clock of a program that does nothing, started the
same way (VM start-up and loading the code: 1.23 s Beamtalk, 0.19 s Erlang), best of two runs (`--runs 2`; the script defaults to 3). Run it yourself with `just bench` (about ten
minutes) or `just bench smoke` (under a minute).

| Program | Input | Beamtalk | Erlang | Beamtalk / Erlang |
|---|---|---|---|---|
| binary-trees | 20 | 15.67s | 1.78s | 8.8x |
| fannkuch-redux | 10 | 5.90s | 0.34s | 17.5x |
| fasta | 1,000,000 | 5.09s | 2.21s | 2.3x |
| k-nucleotide | 250,000 | 9.58s | 0.88s | 10.8x |
| mandelbrot | 2,000 | 12.62s | 0.88s | 14.4x |
| n-body | 1,000,000 | 12.12s | 1.34s | 9.0x |
| pidigits | 10,000 | 3.18s | 2.70s | 1.2x |
| regex-redux | 500,000 | 4.10s | 1.94s | 2.1x |
| reverse-complement | 250,000 | 3.12s | 0.31s | 10.2x |
| spectral-norm | 2,000 | 15.05s | 8.27s | 1.8x |

**Element types (ADR 0166, BT-6610).** The ports now declare what their lists hold
(`List(Body)` in n-body, `List(Tuple)` in fasta, `List(Integer)`, `List(String)` and
typed return types elsewhere), so sends on list elements compile to guarded direct
calls instead of `beamtalk_primitive:send`. The dynamic-site report
(`BEAMTALK_CODEGEN_DIAGNOSTICS=1 beamtalk build --optimize`) went from 52 dynamic
sends to 11, all of them builtin selectors on `String`/`Boolean`. Before and after,
measured back to back in the same session (`--runs 2`, `--optimize`):

| Program | Before | After |
|---|---|---|
| n-body | 27.57s (20.4x) | 12.12s (9.0x) |
| fasta | 6.70s (3.0x) | 5.09s (2.3x) |
| the other eight | within about ±15% either way (noise) | see table above |

The other programs did not move beyond run-to-run noise (this machine is shared).

The machine is shared and virtualised, so the small Erlang times move by tens of
percent between sessions (binary-trees' Erlang time was 1.28 s in an earlier run);
read the ratios as rough.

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

- **The Erlang programs use every core and the Beamtalk ports use one.**
  binary-trees (`rpc:pmap`), fannkuch-redux, k-nucleotide, mandelbrot,
  regex-redux and reverse-complement are parallel in the Game's Erlang version. On
  this 4-core machine part of their lead is just that.
- Ports are written the way a Beamtalk programmer would: immutable `Value`
  bodies in n-body, `Array` vectors in spectral-norm, a `Dictionary` of counts in
  k-nucleotide, and arbitrary-precision `Integer`s in pidigits. Output is built
  as a list of pieces and joined once with `String fromIolist:`, not with `++` in
  a loop (see hot spot 1, BT-6580).

## Hot spots

Every program more than 3x slower than Erlang was profiled with `tprof` (call
time) on a small input; the top finding of each is below. They are
filed as BT-6580, BT-6581 and BT-6582 and are not fixed here.

1. **`++` on a String in a loop is quadratic** (BT-6580). String `++` compiles to
   `iolist_to_binary([A, B])`, which copies the accumulator each time, so a loop
   that appends is O(n²): 80,000 appends of ten bytes take 807 ms, against 6 ms to
   gather them in a list and join once. A first version of reverse-complement that
   read stdin this way spent 74% of its time in `iolist_to_binary/1`: 8.4 s to read
   2.5 MB, and about 14 s overall against 2 s now.
2. **Class-side self-sends pay a shadow-flag check on every call** (BT-6582) (binary-trees,
   mandelbrot, spectral-norm). `beamtalk_class_shadow_flags:body_route/2`,
   `direct_call_ok/2` and `shadow_free/2`, `beamtalk_class_dispatch:class_self_direct_ok/4`
   and `persistent_term:get/2` take about 45% of binary-trees (6.4 million
   `self bottomUp:` / `self check:` sends) and about 25% of spectral-norm.
3. **Sends to values of unknown class are not dispatched directly** (BT-6582) (fasta,
   k-nucleotide, fannkuch-redux). `Tuple at:`, `List first` / `rest` / `take:` and
   `Dictionary at:put:` / `at:ifAbsent:` on a block parameter or an `at:` result go
   through `beamtalk_primitive:send`, `module_for_value` and the class's
   `dispatch/3`: roughly a quarter to a third of fasta and of k-nucleotide.
4. **Value accessors were dynamic sends in n-body** (BT-6582; fixed by `List(Body)`, see above). `o x`, `o mass` inside
   `bodies do: [:o | ...]` cost `beamtalk_primitive:send`,
   `beamtalk_class_derived_cache:generation/0`, `persistent_term:get/2` and
   `atomics:get/2` each time: about 25% of the run, on top of the arithmetic.
5. **`whileTrue:` with `and:` in the condition runs the `and:` block as a closure,
   and the loop threads its locals through `maps:put/3`** (BT-6581) (mandelbrot): 2.2 million
   closure calls and 575,000 map updates for 90,000 pixels, 70% of the run.
6. **`String size` is O(n)** (it counts grapheme clusters), so
   `[offset < s size] whileTrue: [...]` is quadratic. That is the documented
   Unicode behaviour, not a bug, so hoist `size` out of loops. Doing that took 88%
   off reverse-complement. `part:size:` on a String is O(1), which k-nucleotide
   relies on.

fannkuch-redux (7x) is dominated by `take:` / `drop:` on lists
(`lists:sublist/2`, 17%) and the list dispatch of hot spot 3; the Game's Erlang
program flips with pattern matching on the first twelve list elements and an
unrolled `flip/2`, which the Beamtalk port has no equivalent of.
Spectral-norm (2.0x), regex-redux (1.7x; 62% of it is the native `re` module) and
pidigits (0.9x, so faster than the Game's Erlang program; not investigated) are
within 3x and were not profiled.

## Gotchas found while porting

- `//` starts a comment, so integer division is `div:` (`scaled div: unit`).
- `Console print:` writes text. Mandelbrot's bitmap is raw bytes, so its `main:`
  goes out through `file:write/2`, the one FFI call in the package.
- `main:` receives its arguments as plain binaries, not Strings: convert with
  `args first asStringUnchecked asInteger`.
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
