import argparse
import asyncio
import csv
import json
from pathlib import Path
from typing import AsyncIterator

import httpx


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Bulk create short URLs from a file")
    p.add_argument("--file", required=True, help="Input file: .txt (one URL/line) or .csv with url,custom_code,expires_in_seconds")
    p.add_argument("--api-base", default="http://localhost:8000", help="API base URL (default: http://localhost:8000)")
    p.add_argument("--concurrency", type=int, default=50, help="Concurrent requests (default: 50)")
    p.add_argument("--limit", type=int, default=None, help="Only process first N rows")
    p.add_argument("--output", default="codes.jsonl", help="Output JSONL mapping (default: codes.jsonl)")
    return p.parse_args()


async def iter_inputs(path: Path) -> AsyncIterator[dict]:
    if path.suffix.lower() == ".csv":
        with path.open("r", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                yield {
                    "target_url": row.get("url") or row.get("target_url"),
                    "custom_code": row.get("custom_code") or None,
                    "expires_in_seconds": int(row["expires_in_seconds"]) if row.get("expires_in_seconds") else None,
                }
    else:
        # treat as newline-delimited URLs
        with path.open("r") as fh:
            for line in fh:
                url = line.strip()
                if url:
                    yield {"target_url": url}


async def worker(name: int, queue: asyncio.Queue, client: httpx.AsyncClient, api_base: str, outfh) -> None:
    while True:
        item = await queue.get()
        if item is None:
            queue.task_done()
            return
        try:
            resp = await client.post(f"{api_base}/api/v1/urls", json=item, timeout=30.0)
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {"detail": resp.text}
            record = {
                "request": item,
                "status_code": resp.status_code,
                "response": data,
            }
            outfh.write(json.dumps(record) + "\n")
        except Exception as exc:  # noqa: BLE001
            outfh.write(json.dumps({"request": item, "error": str(exc)}) + "\n")
        finally:
            queue.task_done()


async def main() -> None:
    args = parse_args()
    inp = Path(args.file)
    out = Path(args.output)

    queue: asyncio.Queue = asyncio.Queue(maxsize=args.concurrency * 2)

    async with httpx.AsyncClient() as client:
        with out.open("w") as outfh:
            workers = [asyncio.create_task(worker(i, queue, client, args.api_base, outfh)) for i in range(args.concurrency)]

            count = 0
            async for item in iter_inputs(inp):
                await queue.put(item)
                count += 1
                if args.limit and count >= args.limit:
                    break

            for _ in workers:
                await queue.put(None)
            await queue.join()
            for w in workers:
                w.cancel()


if __name__ == "__main__":
    asyncio.run(main())
