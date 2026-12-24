# Lox in Beamtalk

Lox is the language of Robert Nystrom's
[Crafting Interpreters](https://craftinginterpreters.com): small, dynamically
typed, with closures and classes. The book builds it twice, first as an
interpreter that walks the syntax tree and then as a compiler to bytecode and a
virtual machine. Here are both in Beamtalk, and both pass the book's own test
suite.

They are about 1900 lines of code in 66 files, half of them a node of the
syntax tree each, with no Erlang code of their own. The scanner, the parser,
the resolver and the values are the same for both: the walker adds 270 lines
to them, and the compiler with its virtual machine 550.

```beamtalk
(Lox run: "print 1 + 2;") output          // => #("3")

lox := LoxSession spawn
lox run: "fun counter() \{ var n = 0; fun next() \{ n = n + 1; return n; } return next; }"
lox run: "var next = counter(); next();"
(lox run: "print next();") output         // => #("2")
(lox run: "print next + 1;") errors       // => #("Operands must be two numbers or two strings.", "[line 1]")
```

## What runs

The whole language of the book, and these of its tests, unmodified:

| Tests | Files | Tree-walker | Virtual machine |
|---|---:|---:|---:|
| `scanning/`: the tokens of a file | 6 | 6 | the same scanner |
| `expressions/`: an expression as a tree, and its value | 2 | 2 | the same parser |
| everything else but the next row | 241 | 241 | 241 |
| `limit/`: more variables, constants or code than bytecode has room for | 5 | not run | 5 |

The book's own runner skips `limit/` for its tree-walker as well, and two
programs besides that pass here: `number/nan_equality.lox`, and
`limit/stack_overflow.lox`, since calls can nest 10,000 deep and no deeper, in
both interpreters.

[`test/book_test.bt`](test/book_test.bt) runs them in `beamtalk test`, one
test method for each directory and a subclass for each interpreter. It reads
what a program should do from the program's comments, by the rules of the
book's runner: every line of output, every mistake with its line, and the exit
code. The files are the book's, copied into [`upstream/`](upstream/) under their MIT license; see
[`upstream/README.md`](upstream/README.md).

## Running it

```bash
cd lox
./run program.lox            # run a file on the virtual machine
./run --walker program.lox   # or with the tree-walker
./run                        # the prompt: each line is a program, and variables last
beamtalk test                # the book's tests and our own
```

In Beamtalk, `Lox run: source on: #walker` and `LoxSession with: #walker`
choose the tree-walker.

`run` answers the exit codes of the book: 65 for a program that has mistakes,
70 for one that fails while it runs. It answers 64 for a command line it does
not understand, and 74 for a file it cannot read.

## How it is built

```text
String ─▶ Scanner ─▶ List(Token) ─▶ Parser ─▶ List(Stmt) ─▶ Resolver ─▶ List(Stmt) ─┬─▶ Interpreter
                                                                                   └─▶ Compiler ─▶ Chunk ─▶ VirtualMachine
```

`Interpreter` and `VirtualMachine` have a protocol in common,
[`LoxEngine`](src/lox_engine.bt), so a session does not care which it has.

### Types: three recursive unions

A `Token` has a `TokenType`, a union of symbols. The syntax tree is two
unions, `Expr` and `Stmt`, of sealed `Value` classes with one class per kind
of node ([`types.bt`](src/syntax/types.bt)):

```text
type Expr = LiteralExpr | UnaryExpr | BinaryExpr | CallExpr | …
```

`LoxValue` is the third: Lox's `nil`, booleans, numbers and strings are
Beamtalk's own, and functions, classes and instances are `Value` classes
([`runtime/types.bt`](src/runtime/types.bt)). Every class is `typed`, so the
checker follows these through the whole interpreter.

Where the book has a visitor with a method per node, here is one `match:`.
`Interpreter>>evaluate:in:` reads like a table of the language:

```text
expression match: [
  e :: LocalExpr   -> self local: e index in: environment;
  e :: LiteralExpr -> e value;
  e :: CallExpr    -> self call: e in: environment;
  …
```

### The scanner matches bytes

`Scanner` is one `match:` on the start of the source as a `Binary`:
`<<"!=", rest>>` comes before `<<"!", rest>>`, and the rest is what is left
to scan. It is a `Value` that answers a new scanner with one token more, so
nothing in it changes.

### The parser has no state

A parse method takes the tokens that are left, and answers a tuple of what it
read and the tokens after it. The grammar shows in the patterns:
`#(token | rest)`. A mistake raises `LoxSyntaxError`, which the declaration
around it catches; a `Malformed` node takes its place in the tree and parsing
goes on, so one run reports every mistake.

### The resolver turns names into positions

The book's interpreter has a chain of hash tables for its environments, and
its resolver counts how far up the chain a variable is. Here an environment
is one immutable list with the innermost variable first, and the resolver
([`resolver.bt`](src/syntax/resolver.bt)) replaces each name with its position
in that list. Declaring a variable puts a value in front; leaving a block is
going back to the shorter list, which nothing has to restore; and a closure
is a function with the list it was made in.

A list cannot change, but Lox variables can. The resolver also finds out
which variables a program ever assigns. Only those are kept in a `LoxCell`,
whose value is in the process dictionary, where every closure that has the
cell sees the change. The others, parameters most of all, are plain values in
the list. `super` and `this` are variables around a method's parameters, and
need nothing else.

### The tree-walker returns without exceptions

The book's tree-walker throws an exception for `return`. Here a statement
answers how it ended, `#done` or a `Returned` with the value, and a block
stops at the first that is not `#done`. The recursion that runs the
statements of a block is a tail call, so a loop runs in constant space.

### The compiler is a pipeline

A [`Compiler`](src/machine/compiler.bt) is a `Value`. Compiling a node answers
a new compiler, with the node's instructions at the end of its code, so the
code for a node reads in the order in which it runs:

```text
e :: BinaryExpr -> self expression: e left |> expression: e right |> operator: e operator;
```

The book emits a jump first and patches it when it knows how far it goes.
Nothing can be patched here. Instead the part that is jumped over is compiled
on its own, and the jump then written with its size.

### An instruction is four bytes

They are a letter for what to do, a small operand and a large one:
`<<op, a, b:16>>`. The letters are in the comment of `Compiler`, and
`chunk listing` shows them. `fun add(a, b) { return a + b; }` is

```text
l 0 1     get the local variable one below the top of the stack
l 0 1     the same: the stack has grown, so this is b
+ 0 1     add them; a mistake is on line 1
r 0 0     return
n 0 0     what every function ends with: return nil
r 0 0
```

[`VirtualMachine>>run:stack:in:`](src/machine/virtual_machine.bt) matches one
such instruction at the start of a `Binary` and sends itself the same message
with the rest. The program counter is that rest. `op match:` with characters
is a jump table, 25 ns a turn whatever the letter; a pattern for each
instruction, `<<$+, …>>`, would be up to ten times slower (BT-7110).

### The stack is a list

The book's stack is an array that is written in place. Here it is an immutable
list with the top first: pushing and popping are cheap, and a local variable is
found by its distance from the top, which the compiler knows. That is why a
variable far down costs more than one near the top. A call goes on with the
caller's list, where the callee and the arguments are on top. It cannot change
that list, so to return is to go back to the one the caller still has.

The book's upvalues point into the stack and move to the heap when their
variable goes. The resolver already knows which variables are assigned and
captured, so only those are put in a `LoxCell`, when they are made, and a
closure copies the values and cells it needs.

There is no garbage collector, chapter 26 of the book: the BEAM has one, but
for the cells, see below.

### Numbers

Lox numbers are IEEE 754 doubles, and so are Beamtalk's floats, except that
the BEAM raises an error where IEEE has an infinity or "not a number".
`Operators` does the arithmetic on floats and hands the rest to
[`FloatLimits`](src/runtime/float_limits.bt), where the symbols `#infinity`,
`#negativeInfinity` and `#nan` stand for the missing values.

### Why a session is an actor

The cells of a program live in the process that runs it. `LoxSession` is an
actor so that they last from one line of the prompt to the next, and so that
two sessions, as in the tests, share nothing.

Nothing removes a cell when the last closure that has it is gone: that is
work for a garbage collector, and Lox programs run here until they end. A
program that makes instances for hours would grow without bound.

## Benchmarks

The book's benchmarks ([`upstream/test/benchmark/`](upstream/test/benchmark/)),
in seconds as the programs measure them themselves, or until stopped, on a
virtual machine with 4 cores (Erlang/OTP 28). Both interpreters ran a program
at the same time. The first five are the middle one of three runs, the others
a single run. They are not part of `beamtalk test`.

| Benchmark | Tree-walker | Virtual machine | Times faster |
|---|---:|---:|---:|
| `zoo_batch`: batches of 60,000 calls in 10 s | 26 batches | 58 batches | 2.2 |
| `method_call` | 32 | 17 | 1.9 |
| `zoo` | 61 | 36 | 1.7 |
| `properties` | 82 | 57 | 1.4 |
| `invocation` | 46 | 37 | 1.2 |
| `fib`: `fib(35)`, 30 million calls | 104 | 46 | 2.3 |
| `binary_trees` | 204 | 97 | 2.1 |
| `instantiation` | 96 | 75 | 1.3 |
| `trees` | over 300 | 249 | |
| `equality` | over 300 | 111 | |
| `string_equality` | 116 | does not compile | |

The seconds say little about another day: the same program took up to half as
long again in another round. How much faster the virtual machine is changed
less, by up to a third over all the runs we made.

`string_equality` has more than 256 constants in one function. The virtual
machine could use a constant twice, but one of the book's tests,
`limit/no_reuse_constants.lox`, says that it must not.

The benchmarks were written for an interpreter in C, and show it here: a call
of `fib` takes the tree-walker about 3.5 µs and the virtual machine 1.5. The
virtual machine gains the most where a program computes and calls, and the
least in `invocation`, `instantiation` and `properties`, which mostly look up
methods, make instances and read fields: the two share the code for that. Of
the tree-walker's time a good part is not Lox's but goes to the `match:` that
finds the kind of a node, see below.

## Issues found

Writing this found these in Beamtalk, reported while version 0.10.0 was made:

- **Compile time explodes with a recursive type in a message to an actor**
  (BT-7101).
  Passing the syntax tree to `Resolver`, one send, takes 20 of the 21 seconds
  the tree-walker needed to build. With 6 classes in the union it is 9 s, with 8
  more than 50 s.
- **A `match:` over sealed classes is slow** (BT-7097): 80 to 100 ns for each arm that
  does not match, where a tag comparison takes a few. The interpreter's two
  central methods are such matches. Counting the arms `fib` goes through, that
  is some 40% of its time.
- **An early return can cost a throw** (BT-7107). `(self test: x) ifTrue: [^self other: x]`
  is compiled to an exception, which is slower the deeper the stack is, and
  makes the send no tail call. It made the scanner and the parser quadratic
  until they did without it.
- **Binary patterns are tried one after the other** (BT-7110), 11 ns each. The
  scanner is written that way, and the virtual machine avoids it.
- **A class that does not conform to a protocol is not reported** (BT-7111)
  where the package's own protocol is asked for, as `LoxEngine` is.
- **One-line methods of the standard library on Erlang functions cost 60 ns
  extra** (BT-4986), `ProcessDictionary at:` for one, which is every assigned variable.
- **`0.0 negated` answers `0.0`**, not `-0.0` (BT-7102).
- **`"123" asFloat` raises "invalid argument"** without a word about the
  decimal point it wants (BT-7102).
- **A union as a block parameter's type needs parentheses**, and without them
  the compiler reports some 20 errors, none of which says so (BT-7098).
