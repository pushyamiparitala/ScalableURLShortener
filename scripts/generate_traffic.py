import argparse
import asyncio
import json
import random
import time
from pathlib import Path

import httpx


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate traffic against shortened URLs to populate metrics")
    p.add_argument("--codes-file", required=True, help="JSONL from bulk_create (contains response.short_code/short_url) or a plain list of codes")
    p.add_argument("--api-base", default="http://localhost:8000", help="API base URL (default: http://localhost:8000)")
    p.add_argument("--duration", type=int, default=60, help="Duration in seconds (default: 60)")
    p.add_argument("--rps", type=int, default=100, help="Target requests per second (default: 100)")
    p.add_argument("--redirect-ratio", type=float, default=0.5, help="Fraction of requests to /{code} vs /resolve (default: 0.5)")
    p.add_argument("--concurrency", type=int, default=50, help="Concurrent workers (default: 50)")
    return p.parse_args()


def load_codes(path: Path) -> list[str]:
    codes: list[str] = []
    if path.suffix.lower() in {".json", ".jsonl"}:
        with path.open("r") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                resp = obj.get("response") or {}
                code = resp.get("short_code")
                if code:
                    codes.append(code)
    else:
        with path.open("r") as fh:
            for line in fh:
                code = line.strip()
                if code:
                    codes.append(code)
    return codes


async def run_worker(client: httpx.AsyncClient, api_base: str, codes: list[str], redirect_ratio: float, pace: float, end_at: float, counters: dict[str, int]) -> None:
    while time.time() < end_at:
        code = random.choice(codes)
        use_redirect = random.random() < redirect_ratio
        url = f"{api_base}/{code}" if use_redirect else f"{api_base}/api/v1/urls/{code}/resolve"
        try:
            resp = await client.get(url, follow_redirects=False, timeout=10.0)
            key = f"s{resp.status_code}"
            counters[key] = counters.get(key, 0) + 1
        except Exception:
            counters["errors"] = counters.get("errors", 0) + 1
        await asyncio.sleep(pace)


async def main() -> None:
    args = parse_args()
    codes = load_codes(Path(args.codes_file))
    if not codes:
        raise SystemExit("No codes found in input file")

    per_worker_rps = max(1, args.rps // args.concurrency)
    pace = 1.0 / per_worker_rps
    end_at = time.time() + args.duration
    counters: dict[str, int] = {}

    async with httpx.AsyncClient() as client:
        workers = [asyncio.create_task(run_worker(client, args.api_base, codes, args.redirect_ratio, pace, end_at, counters)) for _ in range(args.concurrency)]
        await asyncio.gather(*workers, return_exceptions=True)

    total = sum(v for k, v in counters.items() if k.startswith("s"))
    print(json.dumps({"summary": counters, "total_requests": total}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
