# Tests from Crafting Interpreters

These files come from the repository of
[Crafting Interpreters](https://github.com/munificent/craftinginterpreters)
by Robert Nystrom, at commit
[`4bf13af`](https://github.com/munificent/craftinginterpreters/tree/4bf13afb5bdb0f19cae91483a98e6c3ad51fd332).
They are **unmodified**.

| Here | Upstream | What it is |
|------|----------|------------|
| `test/` | `test/` | The Lox programs that test an interpreter; each says in comments what it should print |
| `test/benchmark/` | `test/benchmark/` | The Lox programs the book measures its interpreters with |

The book's repository has two licenses. Its code, which it defines as the
files ending in `.c`, `.dart`, `.h`, `.java` and `.lox`, has the MIT license,
copied here as [`LICENSE`](LICENSE). Everything else, the text and the
pictures of the book above all, is CC BY-NC-ND 4.0. Only `.lox` files are
here, so the MIT license applies to all of them. They are **not** covered by
the Apache-2.0 license of the rest of this repository. The files themselves
carry no license notice.

Nothing else here comes from that repository: the interpreters in `src/` are
written from the book's description of the language, not from its code.

`test/book_test.bt` and its subclasses run every file in `test/` except the
benchmarks.
