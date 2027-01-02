# Wave Reference Guide

## 1. `wave.yaml` Schema

```yaml
name: my-pipeline          # Optional pipeline display name (default: "pipeline")
steps:
  <step_id>:               # Unique identifier (letters, digits, _, -)
    cmd: <shell command>   # Required. Executed via `sh -c` (Unix) or `cmd /c` (Windows)
    deps: [step_a, step_b] # Optional. Upstream steps that must succeed before this step
    inputs: [src, a.toml]  # Optional. Files or directories hashed for incremental caching
    outputs: [dist/app]   # Optional. Generated paths checked before reusing a cached step
    weight: 4              # Optional. Positive integer weight for critical-path analysis (default: 1)
    cache: true            # Optional. Set to false to always run this step (default: true)
```

### Validation Rules
- At least one step must be defined under `steps:`.
- Every step must define a non-empty `cmd`.
- Every `deps` entry must reference an existing step ID.
- Cycles are rejected immediately with the exact cycle path (e.g. `cycle detected: a -> b -> a`).

---

## 2. How Incremental Caching & Invalidation Work

`wave` uses **content-addressed Merkle SHA-256 hashing** rather than file modification timestamps:

1. **Input Hashing:** For every path in a step's `inputs:`, `wave` recursively reads file contents and hashes them with SHA-256 (automatically ignoring `.git`, `.brainstorm`, `.wave`, `dist`, `node_modules`, and `target`).
2. **Merkle Propagation:** In topological wave order, each step's cache key hashes:
   - `id:<step_id>`
   - `cmd:<cmd>`
   - `dep:<dep_id>=<upstream_merkle_hash>` for each dependency
   - `in:<input_path>=<content_hash>` for each input
3. **Cache Lookup (`.wave/cache.idx`):**
   - A step is marked **`[CACHE]`** when its hash matches, caching is enabled, all declared outputs exist, and no dependency is scheduled to run. The `--force` flag bypasses cache lookups.
   - Otherwise, the step is marked **`[RUN]`**, executed, and its new hash + duration are written to `.wave/cache.idx`.
   - When `0` steps run (100% cache hit), `wave` skips rewriting `.wave/cache.idx` entirely.

### Example Invalidation Flow
Given `check` (`inputs: [core, boundaries]`), `test` (`deps: [check]`, `inputs: [core]`), `build` (`deps: [check]`, `inputs: [core, boundaries]`), and `pack` (`deps: [test, build]`):
- Editing `boundaries/main.bs` changes `boundaries`'s content hash → `check`, `build`, and `pack` run, while any step whose inputs and upstream hashes are unchanged stays `[CACHE]`.
- Editing a step's `cmd` invalidates that step and all its downstream dependents automatically.

---

## 3. Parallel Wave Execution

`wave` schedules steps into topological levels via `dag_waves`:
- **Wave 0:** All steps with no dependencies.
- **Wave k:** All steps whose dependencies all completed in waves `< k`.
- Within each wave:
  - Cached steps are skipped immediately.
  - A single runnable step runs directly via `Proc.exec` and prints its stdout.
  - Multiple runnable steps execute **concurrently across OS threads** via `Proc.exec_batch`.
- If any step in a wave fails (non-zero exit), execution stops immediately and downstream waves do not run.

---

## 4. CI & PR Integration (`wave affected`)

In CI pipelines where there is no local `.wave/cache.idx`, feed changed files from `git diff` into `wave affected`:

```bash
CHANGED=$(git diff --name-only origin/master...HEAD | paste -sd, -)
wave affected --changed "$CHANGED"
```

You can also export a Mermaid diagram of the pipeline for PR comments or docs:

```bash
wave graph --mermaid
```

---

## 5. Architecture & Modules

| Module | Purity | Responsibility |
| :--- | :---: | :--- |
| `core/schema.bs` | Pure | Parses `wave.yaml` via `std.yaml`, builds `Dag` via `brainstorm-dag`, computes Merkle step hashes |
| `core/planner.bs` | Pure | Subgraph slicing (`--target`), wave & critical-path planning, `RUN`/`CACHE` classification, `match_changed_steps` |
| `core/cache.bs` | Pure | `.wave/cache.idx` tab-delimited parser and serializer |
| `boundaries/main.bs` | Boundary (`Cli, Clock, Env, Fs, Proc`) | CLI flag parsing, recursive SHA-256 input hashing, parallel wave execution, cache persistence |

## Benchmarks

Declare independent workloads in `wave.yaml` (auto-discovered at `wave.yaml`, `wave.yml`, `.github/wave/wave.yaml`, `.github/wave/wave.yml`, `.github/wave.yaml`, or `.github/wave.yml`). A benchmarks-only file works without steps. Only run trusted configurations because Wave executes command strings through the platform shell, including warmups. Choose repeatable commands without destructive side effects.

```yaml
benchmarks:
  check:
    command: brainstorm --project . check
    preset: quick
  lexer:
    function: lexer.count_tokens
    input: core/full_parser.bs
    preset: standard
```

Run from the project root. Paths are relative to the working directory even when selecting another file.

```sh
wave bench list
wave bench --dry-run
wave bench
wave bench --advisory
wave bench --markdown --summary bench-summary.md
wave bench lexer
wave bench history --target lexer
wave bench --file benchmarks.yaml
```

| Preset | Warmups | Recorded samples |
|---|---:|---:|
| quick | 1 | 5 |
| standard (default) | 3 | 20 |
| micro | 5 | 100 |
| expensive | 0 | 3 |

- **command** measures a fresh shell invocation including startup and output capture. Optional `setup` runs untimed before each warmup and recorded sample (useful for clearing caches on cold benchmarks). Wave runs cases serially without its step cache.
- **function** requires a public Brainstorm function taking one str and returning int in core/<module>.bs. The generated release project under .brainstorm copies explicit core imports recursively. External dependencies, custom capabilities and other signatures are unsupported. Use a command for these cases. The input must be a nonempty text file. Each sample launches a harness that reads the fixture, computes a reference result and doubles the batch up to 2^24 calls until it lasts at least 50 ms. Only the final loop is timed. Its sum must match the reference multiplied by the call count. Use deterministic functions with results small enough to avoid overflow. Consistency is not an independent correctness test.
- **Timing & Peak Memory:** Wave measures sub-millisecond elapsed time and peak resident memory (RSS) across the child process tree (via `getrusage` on Linux/macOS and Windows Job Objects / `GetProcessMemoryInfo` on Windows when Python is available, falling back cleanly to `Clock.now_ms` otherwise).
- **CI & Markdown Summaries:** Pass `--markdown` to print a Markdown table of median time, min/max range, peak memory, deltas, and status. Pass `--summary <path>` to append the table to a file. When `GITHUB_STEP_SUMMARY` is set (automatic in GitHub Actions), Wave appends the Markdown table to the job summary automatically. Pass `--advisory` to run all benchmarks, record failures, write the summary, and exit `0` even when a `min_speedup` gate fails.
- History is append-only JSON Lines in .wave/benchmarks/history.jsonl. Each case saves its ID, workload, preset, Unix time, Git HEAD when available, compatibility key, median/min/max time, samples, and peak memory (`median_rss_bytes`, `samples_rss_bytes`). The key matches ID, preset, command or symbol, optional setup, fixture contents and Windows versus Unix. Positive deltas mean slower or higher memory. Use separate histories per host and toolchain. Do not run concurrent writers in one checkout.
- For CI, restore history before running and upload it afterward. A dirty checkout still records HEAD.

### Require a faster run

Run once without a threshold to record a baseline. Then add an optional gate to a command or function.

```yaml
benchmarks:
  check:
    command: brainstorm --project . check
    preset: quick
    min_speedup: 10%
```

With a previous median of 100 ms, 90 ms passes and 91 ms fails. Wave compares the actual medians before rounding the displayed change. Use a whole percentage from 0% (no slowdown) through 99%. Without this field the comparison is advisory.

Run `wave bench` before deployment and require exit status zero. Missing compatible history or a missed target fails the command. Failed measurements stay in history but cannot become the next baseline. Records from older Wave versions count as accepted. Each passing run becomes the new target, so use a positive threshold for an optimization goal that should keep advancing. For a single optimization, remove the threshold after meeting it.
