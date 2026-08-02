# STARK samples

Eighteen worked programs covering the STARK language as the `starkc` compiler
actually implements it today. Every one of them was written against the
compiler and **runs** — nothing here is aspirational, and where the
implementation refuses something the language nominally allows, the sample says
so in a comment rather than quietly avoiding it.

```sh
./run-all.sh          # human-facing: pass/fail per case
python3 verify.py --stark <path/to/stark> --starkc <path/to/starkc>
```

`run-all.sh` is for reading; `verify.py` is the machine-checkable contract. It
drives every case in [`manifest.json`](manifest.json), which records the outcome
each one must produce **per engine** — front end, HIR interpreter, MIR, native —
and writes `results.json` for CI to keep as evidence. An unexpected *pass* fails
just as loudly as a break: a reproducer that silently starts working means an
expectation went stale, not that the suite is healthy.

That builds nothing; it expects a release compiler at
`~/Documents/GitHub/stark/starkc/target/release/`. Point it elsewhere with
`STARKC_DIR=/path/to/starkc ./run-all.sh`. To build the compiler:

```sh
cd /path/to/starkc && cargo build --release
```

Current status: **34 checks, all passing.**

## The samples

| # | Sample | What it demonstrates | How to run |
|---|--------|----------------------|------------|
| 01 | `01-hello` | Primitive types, bindings, functions, blocks-as-expressions | `stark run` |
| 02 | `02-control-flow` | `if`/`while`/`loop`/`for`, `break` with a value, no pattern guards | `stark run` |
| 03 | `03-ownership` | Moves, `Copy`, partial moves, `Drop`, drop order, `swap`/`replace` | `stark run` |
| 04 | `04-borrowing` | `&` XOR `&mut`, reference returns without lifetime annotations, slices | `stark run` |
| 05 | `05-data-modelling` | Structs, enums with payloads, exhaustive `match`, a state machine | `stark run` |
| 06 | `06-generics` | Generic functions/types, trait bounds, turbofish, monomorphisation | `stark run` |
| 07 | `07-traits` | Custom traits, default methods, associated types, `Display`/`Eq`/`Ord`/`From` | `stark run` |
| 08 | `08-collections` | `Vec`, `String`, `HashMap`, `HashSet`, `Box`, arrays, slices | `stark run` |
| 09 | `09-iterators` | `for` over every iterable, and `impl Iterator` for your own type | `stark run` |
| 10 | `10-error-handling` | `Result`/`Option`, `?`, custom error types, `panic` vs. recoverable failure | `stark run` |
| 11 | `11-numeric-safety` | Trapping arithmetic, checked wrappers, IEEE floats, + 6 programs that trap | `stark run`, `starkc run traps/*.stark` |
| 12 | `12-modules` | `mod`/`use`, nested modules, `pub`, enforced privacy | `stark run` |
| 13 | `13-testing` | `fn test_*`, `tests/*.stark`, `examples/*.stark`, `--ignored` | `stark test` |
| 14 | `14-math` | Math builtins, 3D vectors, 3x3 matrices, Newton, Simpson, statistics | `stark run` |
| 15 | `15-capabilities` | Manifest-declared host authority: clock, env, args, random; plus file I/O | `stark build`, `starkc run file-io.stark` |
| 16 | `16-algorithms` | Three sorts, binary search, number theory, BFS, DP, text processing | `stark run` |
| 17 | `17-expression-evaluator` | A complete little language: lexer, parser, arena AST, evaluator, constant folding | `stark run` |
| 18 | `18-tensor-shapes` | The `tensor` extension: compile-time shape checking, + 7 rejected programs | `starkc check --extension tensor` |

If you read only one, read **17**. It is the one that answers "could I build
something in this?" rather than "what features does it have?".

## What the language actually is

- Ownership and borrowing, Rust-shaped, with **no garbage collector and no
  reference counting**. One `&mut` XOR many `&`, checked at compile time.
- **No lifetime annotations.** Three structural rules replace them: no
  reference-typed fields in declarations, a returned reference must derive from
  a reference parameter and takes the shortest input lifetime, and `let`-bound
  borrows are lexically scoped to end-of-block.
- **Everything traps.** Integer overflow, division and remainder by zero,
  out-of-bounds indexing, and failing `as` casts abort — in debug *and*
  release. There is no wrapping and no UB. Destructors do not run on a trap.
- Generics with trait bounds, associated types, and monomorphisation.
  Operators on generic parameters desugar to `Eq`/`Ord`/`Num`.
- Errors are values: `Option<T>`, `Result<T, E>`, `?`.
- Host authority is **declared, not ambient**: a package with no `capabilities`
  in its manifest cannot read the clock, the environment, or the network.

## What Core v1 deliberately does not have

No `async`/`await`, no closures or lambdas, no `unsafe`, no raw pointers, no
trait objects (`dyn`), no lifetime annotations, no `Rc`/`RefCell`, no actors,
no tensors in the core. Also absent, and worth knowing before you write any
STARK: no pattern guards, no `|` alternatives, no range patterns, no
destructuring `let`, no `const` items, no string interpolation or `format!`,
and no `Char`↔integer casts.

The samples show the idiom for each of those. In particular:
`return` and `break` are **statements, not expressions**, so a match arm that
wants to exit uses a deferred `let` plus Unit-valued arms — sample 10 and the
parser in sample 17 both do this repeatedly.

## Two limitations worth planning around

**Iterator adaptors do not work.** `map`, `filter`, `fold`, `collect`,
`count`, `any`, `all` type check but have no lowering, and are refused with
E0105 and the advice "use a 'for' loop over the iterator instead". With no
closures there would be nothing idiomatic to pass them anyway. Sample 09 writes
each one out as the loop it would have been.

**`Box<T>` cannot be dereferenced.** You can *build* a recursive tree with
`Box` (sample 08 does), but a function holding a `&Box<Expr>` child has no way
to look inside it — traversal is only possible by consuming the tree with
`Box::into_inner`. That is fine for one pass and useless when you want to
render, evaluate, and measure the same tree. Sample 17 therefore uses an
**arena**: nodes in one `Vec`, children as indices. That is a standard
technique in ownership languages, not a hack, and it is what to reach for.

## Compiler defects these samples uncovered

Six, each with a minimal reproduction in [`defects/`](defects/). Three were
false positives that cost a workaround; **three were soundness holes** —
programs the front end accepted and then executed wrongly.

**All six are now fixed upstream**, under work package WP-DEV-134-139
(CD-335 … CD-340). The repros are kept as the historical record and as live
regression checks — `manifest.json` records the outcome each one should produce
against a *current* compiler, which is the opposite of what its file header
describes. That inversion is deliberate: the headers document the defect, the
manifest documents the fix.

| # | Repro | Severity | Summary |
|---|-------|----------|---------|
| 1 | `defects/01-try-operator-does-not-convert.stark` | **FIXED** CD-335 (DEV-134) | `?` does not convert the error type and does not require that a conversion exist. A `Result<_, Low>` propagates through a function returning `Result<_, High>` with no `impl From<Low> for High` anywhere. The front end accepts it; the wrongly-typed value then hits "non-exhaustive match reached" at run time. |
| 2 | `defects/02-field-moves-are-not-tracked.stark` | **FIXED** CD-338 (DEV-135) | Moves of individual struct fields are not tracked, so the same field can be moved out twice. The front end accepts it; the interpreter reports "internal compiler error: use of moved or invalid field". |
| 3 | `defects/03-conditional-move-false-positive.stark` | **FIXED** CD-337 (DEV-136) | A move on a path that `return`s is treated as having happened on the fall-through path. `if flag { return out; } out.push('a');` is refused with E0100. |
| 4 | `defects/04-loop-condition-borrow-outlives-body.stark` | **FIXED** CD-336 (DEV-137) | The receiver auto-borrow taken by a method call in a `while` *condition* is live across the whole body, so `while i < v.len() { v[i] = 5; }` is refused with E0101. |
| 5 | `defects/05-iterator-str-item-consumed-by-first-use.stark` | **FIXED** CD-340 (DEV-138) | The `&str` an iterator yields is consumed by its first use: calling `String::from(word)` twice on the same `split` item fails at run time with "use of unavailable value", uncaught by the front end. |
| 6 | `defects/06-impl-bounds-invisible-to-operators.stark` | **FIXED** CD-339 (DEV-139) | Operator desugaring consults only function-level generic bounds, so `impl<T: Ord> Pair<T> { ... self.a > self.b ... }` is refused with E0500 even though the impl declares the bound. |

Each defect file states what the compiler does today and what it should do
instead. Where a sample had to work around one, the workaround carries a
comment naming the defect, so nothing here silently pretends the language is
smoother than it is.

Two smaller notes, which are limitations rather than defects but bite the same
way: `Int32::MIN`/`Int64::MIN` cannot be written as literals (the magnitude is
out of range before the unary minus applies — build them by subtraction), and
the native backend does not yet lower `IOError`, so `read_file`/`write_file`
run under the interpreter but not under `stark build`.

## Running against a different compiler

Everything is driven by two binaries:

- `stark` — the package tool: `run`, `build`, `test`, `check`, `fmt`, `doc`
- `starkc` — the single-file driver: `check`, `run`, `parse`, and the extension
  and ONNX subcommands

The samples in 01–17 are ordinary packages with a `starkpkg.json`, so they work
with any `stark` on your `PATH` if you `cd` into them first. Sample 18 has no
manifest, because the tensor extension is only reachable through `starkc`.

Every file here is canonically formatted, so `stark fmt --check` is clean in
each package — that is itself a check on the formatter, since it has now been
run over 5,500 lines it did not generate.
