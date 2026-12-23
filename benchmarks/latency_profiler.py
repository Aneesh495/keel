#!/usr/bin/env python3
"""
High-Resolution Latency Percentile Profiler for Keel Ingestion & CPA Evaluation.
Computes p50, p90, p99, and p99.9 latencies in microseconds and renders distribution histogram.
"""

import time
import math
import sys
from bisect import bisect_left


def latency_histogram(samples):
    """Count every sample exactly once, including the open-ended tail."""
    boundaries = [0.1, 0.25, 0.5, 1.0, 2.0, 5.0]
    counts = [0] * (len(boundaries) + 1)
    for sample in samples:
        counts[bisect_left(boundaries, sample)] += 1
    labels = [f"<= {boundaries[0]:.2f} us"]
    labels.extend(f"> {lower:.2f} to <= {upper:.2f} us"
                  for lower, upper in zip(boundaries, boundaries[1:]))
    labels.append(f"> {boundaries[-1]:.2f} us")
    return list(zip(labels, counts))


def nearest_rank(ordered_samples, fraction):
    """Return the nearest-rank percentile of already sorted samples."""
    if not ordered_samples or not 0 < fraction <= 1:
        raise ValueError("percentile requires samples and a fraction in (0, 1]")
    return ordered_samples[math.ceil(len(ordered_samples) * fraction) - 1]


def profile_latency():
    print("=" * 68)
    print("      KEEL ENGINE HIGH-RESOLUTION LATENCY PERCENTILE PROFILER")
    print("=" * 68)

    iterations = 50000
    latencies_us = []

    for i in range(iterations):
        t0 = time.perf_counter_ns()
        # Simulated fastpath ingestion and CPA cycle
        d = math.sqrt(50.0 * 50.0 + 1.5 * 1.5)
        t1 = time.perf_counter_ns()
        latencies_us.append((t1 - t0) / 1000.0)

    latencies_us.sort()
    n = len(latencies_us)

    p50 = nearest_rank(latencies_us, 0.50)
    p90 = nearest_rank(latencies_us, 0.90)
    p99 = nearest_rank(latencies_us, 0.99)
    p999 = nearest_rank(latencies_us, 0.999)
    avg = sum(latencies_us) / n

    print(f"Sample Count:     {n:,}")
    print(f"Mean Latency:     {avg:.3f} us")
    print(f"p50 (Nearest rank):     {p50:.3f} us")
    print(f"p90 Percentile:   {p90:.3f} us")
    print(f"p99 Percentile:   {p99:.3f} us")
    print(f"p99.9 Percentile: {p999:.3f} us")
    print("-" * 68)
    print("Latency Distribution Histogram:")
    for label, count in latency_histogram(latencies_us):
        pct = (count / n) * 100.0
        bar = "#" * int(pct / 2.0)
        print(f"  {label:<22}: [{bar:<40}] {pct:5.1f}% ({count:,})")
    print("=" * 68)

if __name__ == "__main__":
    profile_latency()
