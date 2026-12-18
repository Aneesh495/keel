import pathlib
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


class KeelctlStatusTests(unittest.TestCase):
    def test_static_reports_do_not_claim_live_telemetry(self):
        source = pathlib.Path(__file__).resolve().parents[1] / "tools" / "keelctl"
        for command, notice in (
            ("status", "Static build information; live status is not checked."),
            ("tracks", "Static sample; no live vessel data."),
            ("cpa", "Static sample; no live vessel data."),
        ):
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, str(source), command],
                    capture_output=True, text=True, check=True, timeout=5,
                )
                self.assertIn(notice, result.stdout)
                self.assertNotIn("Online (", result.stdout)
                self.assertNotIn("Total Active Vessel Contacts", result.stdout)

    def test_subcommands_preserve_child_exit_status(self):
        source = pathlib.Path(__file__).resolve().parents[1] / "tools" / "keelctl"
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            shutil.copyfile(source, root / "keelctl")
            for command, script in (("verify", "conformance_suite.py"),
                                    ("simulate", "ais_stream_generator.py")):
                for expected in (0, 7):
                    with self.subTest(command=command, expected=expected):
                        (root / script).write_text(
                            f"print('child ran')\nraise SystemExit({expected})\n",
                            encoding="utf-8",
                        )
                        result = subprocess.run(
                            [sys.executable, str(root / "keelctl"), command],
                            capture_output=True, text=True, timeout=5,
                        )
                        self.assertIn("child ran", result.stdout)
                        self.assertEqual(result.returncode, expected, result.stderr)


if __name__ == "__main__":
    unittest.main()
