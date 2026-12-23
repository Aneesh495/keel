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
    def test_missing_make_is_explained(self):
        result = subprocess.run([sys.executable, str(RUNNER)], env={**os.environ, "PATH": ""},
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Could not start benchmark stage", result.stderr)
        self.assertIn("make", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_preserves_stage_failures_and_stops(self):
        for failure in ("make", "throughput", "latency", None):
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
                python_entry("throughput_eval.py", "throughput")
                python_entry("latency_profiler.py", "latency")
                result = subprocess.run(
                    [sys.executable, str(workloads / RUNNER.name)], cwd=root,
                    env={**os.environ, "PATH": str(commands) + os.pathsep + os.environ["PATH"]},
                    text=True, capture_output=True, check=False,
                )
                ordered = ["make", "throughput", "latency"]
                if failure:
                    ordered = ordered[:ordered.index(failure) + 1]
                self.assertEqual(result.returncode, 7 if failure else 0,
                                 result.stdout + result.stderr)
                self.assertEqual(
                    [line for line in result.stdout.splitlines()
                     if line in {"native", "make", "throughput", "latency"}],
                    ordered,
                )

    def test_suite_builds_changed_benchmark_before_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workloads = root / "benchmarks"
            workloads.mkdir()
            shutil.copy2(RUNNER, workloads / RUNNER.name)
            (root / "bin").mkdir()
            binary = root / "bin/fastpath_bench"
            binary.write_text("#!/bin/sh\necho stale-binary\n")
            binary.chmod(0o755)
            source = root / "source.sh"
            source.write_text("#!/bin/sh\necho fresh-binary\n")
            source.chmod(0o755)
            os.utime(binary, (1, 1))
            (root / "Makefile").write_text(
                "bench: bin/fastpath_bench\n\t./bin/fastpath_bench\n"
                "bin/fastpath_bench: source.sh\n\tcp source.sh bin/fastpath_bench\n",
                encoding="utf-8",
            )
            for name in ("throughput_eval.py", "latency_profiler.py"):
                (workloads / name).write_text("print('stage complete')\n")
            result = subprocess.run(
                [sys.executable, str(workloads / RUNNER.name)], cwd=root,
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("fresh-binary", result.stdout)
            self.assertNotIn("stale-binary", result.stdout)


class LatencyHistogramTests(unittest.TestCase):
    def test_nearest_rank_percentiles_at_exact_rank_boundaries(self):
        from importlib.util import spec_from_file_location, module_from_spec
        spec = spec_from_file_location("keel_latency_profiler", RUNNER.with_name("latency_profiler.py"))
        profiler = module_from_spec(spec)
        spec.loader.exec_module(profiler)
        ordered = list(range(1, 1001))
        self.assertEqual([profiler.nearest_rank(ordered, p) for p in (.5, .9, .99, .999)],
                         [500, 900, 990, 999])
        self.assertEqual(profiler.nearest_rank([2], 1), 2)
        for values, p in (([], .5), ([1], 0), ([1], 1.1), ([1], float("nan"))):
            with self.subTest(values=values, p=p), self.assertRaises(ValueError):
                profiler.nearest_rank(values, p)

    def test_report_uses_nearest_rank_for_known_sample_distribution(self):
        from contextlib import redirect_stdout
        from importlib.util import spec_from_file_location, module_from_spec
        from io import StringIO
        from itertools import chain
        from unittest.mock import patch
        spec = spec_from_file_location("keel_latency_profiler", RUNNER.with_name("latency_profiler.py"))
        profiler = module_from_spec(spec)
        spec.loader.exec_module(profiler)
        timestamps = chain.from_iterable((0, duration) for duration in range(1, 50001))
        output = StringIO()
        with patch.object(profiler.time, "perf_counter_ns", side_effect=timestamps), redirect_stdout(output):
            profiler.profile_latency()
        for label, value in (("p50", "25.000"), ("p90", "45.000"),
                             ("p99", "49.500"), ("p99.9", "49.950")):
            self.assertRegex(output.getvalue(), rf"(?m)^{label} .*:\s+{value} us$")

    def test_profile_output_counts_slow_samples_instead_of_dropping_them(self):
        from contextlib import redirect_stdout
        from importlib.util import spec_from_file_location, module_from_spec
        from io import StringIO
        from itertools import chain
        from unittest.mock import patch
        import re

        spec = spec_from_file_location("keel_latency_profiler", RUNNER.with_name("latency_profiler.py"))
        profiler = module_from_spec(spec)
        spec.loader.exec_module(profiler)
        timestamps = chain.from_iterable((0, duration) for duration in [100] * 49998 + [6000] * 2)
        output = StringIO()
        with patch.object(profiler.time, "perf_counter_ns", side_effect=timestamps), redirect_stdout(output):
            profiler.profile_latency()
        rendered = output.getvalue()
        histogram = rendered.split("Latency Distribution Histogram:", 1)[1]
        counts = [int(value.replace(",", "")) for value in re.findall(r"\(([0-9,]+)\)", histogram)]
        self.assertEqual(sum(counts), 50000)
        self.assertRegex(histogram, r"> 5\.00 us\s*:.*\(2\)")

    def test_histogram_retains_overflow_samples_and_disjoint_labels(self):
        from importlib.util import spec_from_file_location, module_from_spec

        source = RUNNER.with_name("latency_profiler.py")
        spec = spec_from_file_location("keel_latency_profiler", source)
        profiler = module_from_spec(spec)
        spec.loader.exec_module(profiler)
        samples = [0.0, 0.1, 0.101, 0.25, 0.5, 1.0, 2.0, 5.0, 5.001, 100.0]
        rows = profiler.latency_histogram(samples)
        self.assertEqual([count for _, count in rows], [2, 2, 1, 1, 1, 1, 2])
        self.assertEqual(sum(count for _, count in rows), len(samples))
        self.assertEqual(rows[0][0], "<= 0.10 us")
        self.assertEqual(rows[-1][0], "> 5.00 us")
        self.assertEqual(rows[1][0], "> 0.10 to <= 0.25 us")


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
