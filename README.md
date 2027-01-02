# wave

Fast, content-addressed incremental DAG pipeline runner written in [Brainstorm](https://github.com/James-Danforth/brainstorm), powered by [`brainstorm-dag`](https://github.com/James-Danforth/brainstorm-dag) and `std.yaml`.

Define build, test, lint, and release steps in a single `wave.yaml`. `wave` hashes declared inputs with SHA-256, propagates changes through a Merkle dependency graph, executes independent steps concurrently in parallel waves, and skips unchanged work in **<1 ms**.

## Features
- **[Benchmarks](docs/reference.md#benchmarks)** Run configured commands or Brainstorm functions with `wave bench`, measure time & peak memory (RSS), compare against history, and auto-publish Markdown summaries to `$GITHUB_STEP_SUMMARY`.
- **Declarative `wave.yaml`:** Define steps, `deps`, `inputs` (files or directories), `outputs` (generated paths relative to the working directory), `weight`, and `cache: true|false`.
- **Content-Addressed Merkle Caching:** Hashes each step's `id`, `cmd`, input file contents (SHA-256), and upstream Merkle hashes — immune to timestamp drift.
- **Parallel Wave Execution:** Groups independent steps via `dag_waves` and executes each wave concurrently across OS threads (`Proc.exec_batch`).
- **Targeted & Blast-Radius Queries:** Run only what's needed for a target (`--target <step>`), compute affected steps from changed files (`wave affected --changed ...`), and inspect the critical path (`wave plan`).
- **Graph Visualization:** Export ASCII waves, Mermaid flowcharts, or Graphviz DOT directly from your `wave.yaml`.
- **Zero-Daemon Single Binary:** ~250 KB native LLVM executable with compile-time capability sandboxing.

Declare generated artifacts in `outputs` so missing artifacts trigger a rebuild. When a step will run, its dependents run too.

## Quickstart

1. Create a `wave.yaml` in your project root:

```yaml
name: my-service
steps:
  check:
    cmd: brainstorm --project . check
    inputs: [brainstorm.toml, core, boundaries]
    weight: 2
  test:
    cmd: brainstorm --project . test --strict
    deps: [check]
    inputs: [core]
    weight: 4
  build:
    cmd: brainstorm --project . build --release
    deps: [check]
    inputs: [core, boundaries]
    weight: 6
  pack:
    cmd: brainstorm --project . pack
    deps: [test, build]
    weight: 2
```

2. Preview the execution plan (without running anything):

```bash
wave plan
```

3. Run the pipeline (cold run executes parallel waves; warm run skips unchanged steps in <1 ms):

```bash
wave run
```

## Commands

| Command | Description |
| :--- | :--- |
| `wave run [flags]` | Execute waves in parallel, skipping cached steps |
| `wave plan [flags]` | Preview `RUN` vs `CACHE` per wave, step hashes, and critical path |
| `wave graph [--ascii\|--mermaid\|--dot]` | Render the pipeline DAG |
| `wave affected --changed <p1,p2>` | List steps impacted by changed file paths in topological order |
| `wave cache status` | Show number of cached entries in `.wave/cache.idx` |
| `wave cache clear` | Delete `.wave/cache.idx` to force a clean run |
| `wave --version` / `wave --help` | Print version or usage |

### Common Flags
- `-f, --file <path>` — Path to pipeline YAML (default: `wave.yaml`)
- `-t, --target <id>` — Slice the DAG to only `<id>` and its transitive ancestors
- `--force` — Ignore cached hashes and run all selected steps
- `--dry-run` — Same as `wave plan`

## Documentation

See **[docs/reference.md](docs/reference.md)** for the full `wave.yaml` schema, Merkle caching & invalidation internals, CI/PR integration examples, and local build instructions.

## Build from Source

```bash
brainstorm --project . deps
brainstorm --project . check
brainstorm --project . test --strict
brainstorm --project . build --release
```
