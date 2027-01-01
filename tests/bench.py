"""Exercise the release binary in an isolated benchmark-only project."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    config = root / "wave.yaml"
    history = root / ".wave/benchmarks/history.jsonl"

    def run(*args, ok=True):
        result = subprocess.run([binary, "bench", *args], cwd=root,
                                text=True, capture_output=True, timeout=120)
        assert (result.returncode == 0) == ok, result
        return result.stdout

    config.write_text("""benchmarks:
  version:
    command: python --version
    preset: expensive
  scan:
    function: scan.count
    input: sample.txt
    preset: quick
""")
    (root / "core").mkdir()
    (root / "core/scan.bs").write_text("""pub fn count(src: str) -> int {
  let mut n = 0
  for i in 0..src.len() {
    if src.byte_at(i) == 97 { n += 1 }
  }
  n
}
""")
    fixture = root / "sample.txt"
    fixture.write_text("abc" * 10000)
    assert "scan" in run("list")
    run("--dry-run")
    assert not history.exists()
    assert "no baseline" in run()
    assert "%" in run("version")
    assert len(run("history", "--target", "version").strip().splitlines()) == 2
    fixture.write_text("def" * 10000)
    assert "no baseline" in run("scan")
    rows = [json.loads(line) for line in run("history").splitlines() if line.strip()]
    assert len(rows) == 4
    for row in rows:
        samples = row["samples_ns"]
        assert len(samples) == (3 if row["id"] == "version" else 5)
        assert sorted(samples)[len(samples) // 2] == row["median_ns"] > 0
    original = config.read_text()
    gated = original.replace("preset: expensive", "preset: expensive\n    min_speedup: 10%")
    config.write_text(gated.replace("version:", "unseen:"))
    assert "no matching baseline" in run("unseen", ok=False)
    config.write_text(gated)
    # Use synthetic legacy medians so results don't depend on runner speed.
    baseline = next(row for row in rows if row["id"] == "version")
    baseline.pop("passed")
    def seed(ns):
        with history.open("a") as f:
            f.write(json.dumps(dict(baseline, median_ns=ns), separators=(",", ":")) + "\n")

    seed(1)
    for _ in range(2):
        assert "required 10%" in run("version", ok=False)
        rejected = json.loads(history.read_text().splitlines()[-1])
        assert rejected["passed"] is False and rejected["previous_ns"] == 1
    seed(100_000_000_000)
    run("version")
    assert json.loads(history.read_text().splitlines()[-1])["passed"] is True
    before = history.read_bytes()
    run("missing", ok=False)
    for definition in ("command: exit 7", "command: echo ok\n    preset: typo",
                       "command: echo ok\n    min_speedup: 100%",
                       "command: echo ok\n    min_speedup: 10",
                       "command: echo ok\n    function: scan.count",
                       "function: scan.count\n    input: missing.txt",
                       "function: ../bad\n    input: sample.txt"):
        config.write_text("benchmarks:\n  bad:\n    " + definition + "\n")
        run(ok=False)
    assert history.read_bytes() == before
