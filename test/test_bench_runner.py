"""Exercise the Keel benchmark entrypoint with disposable workload programs."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest


RUNNER = Path(__file__).resolve().parents[1] / "benchmarks" / "bench_runner.py"


class BenchmarkRunnerTests(unittest.TestCase):
    def test_preserves_stage_failures_and_stops(self):
        for failure in ("native", "make", "throughput", "latency", None):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                workloads = root / "benchmarks"
                workloads.mkdir()
                shutil.copy2(RUNNER, workloads / RUNNER.name)
                commands = root / "bin"
                commands.mkdir()

                def shell_entry(path, label):
                    path.write_text(
                        "#!/bin/sh\n"
                        f"printf '%s\\n' {label}\n"
                        f"exit {7 if label == failure else 0}\n",
                        encoding="utf-8",
                    )
                    path.chmod(0o755)

                def python_entry(name, label):
                    (workloads / name).write_text(
                        f"print({label!r})\nraise SystemExit({7 if label == failure else 0})\n",
                        encoding="utf-8",
                    )

                shell_entry(commands / "make", "make")
                if failure != "make":
                    shell_entry(commands / "fastpath_bench", "native")
                python_entry("throughput_eval.py", "throughput")
                python_entry("latency_profiler.py", "latency")
                result = subprocess.run(
                    [sys.executable, str(workloads / RUNNER.name)], cwd=root,
                    env={**os.environ, "PATH": str(commands) + os.pathsep + os.environ["PATH"]},
                    text=True, capture_output=True, check=False,
                )
                ordered = ["make" if failure == "make" else "native", "throughput", "latency"]
                if failure:
                    ordered = ordered[:ordered.index(failure) + 1]
                self.assertEqual(result.returncode, 7 if failure else 0,
                                 result.stdout + result.stderr)
                self.assertEqual(
                    [line for line in result.stdout.splitlines()
                     if line in {"native", "make", "throughput", "latency"}],
                    ordered,
                )


if __name__ == "__main__":
    unittest.main()
