"""Load test script for check throughput against local mock-target (13-TESTING §2)."""

from __future__ import annotations

import argparse
import time
from concurrent.futures import ThreadPoolExecutor

from app.modules.checks.service import execute_http_check
from app.modules.monitors.enums import HttpMethod


def run_load_test(target_url: str, total_checks: int, concurrency: int) -> None:
    """Execute concurrent synthetic checks against mock-target and print latency stats."""
    started = time.perf_counter()

    def _one(_idx: int) -> bool:
        res = execute_http_check(
            url=target_url,
            method=HttpMethod.GET,
            headers=[],
            body=None,
            expected_status_codes="200-299",
            assertions=[],
            timeout_ms=5000,
            follow_redirects=True,
            allow_private=True,
            user_agent="StackWatch-LoadTest/1.0",
        )
        return res.success

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(_one, range(total_checks)))

    elapsed = time.perf_counter() - started
    passed = sum(1 for ok in results if ok)
    print(
        f"Completed {total_checks} checks ({passed} passed) in {elapsed:.2f}s "
        f"({total_checks / max(elapsed, 0.001):.1f} checks/s)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="StackWatch synthetic check load test")
    parser.add_argument("--url", default="http://127.0.0.1:8081/ok")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=32)
    args = parser.parse_args()
    run_load_test(args.url, args.count, args.concurrency)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
