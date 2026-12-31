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
