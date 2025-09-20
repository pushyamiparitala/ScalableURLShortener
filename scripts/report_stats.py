import argparse
import asyncio
import csv
import json
from pathlib import Path

import httpx


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch metadata and summarize hit counts for short codes")
    p.add_argument("--codes-file", required=True, help="JSONL from bulk_create or a plain list of short codes")
    p.add_argument("--api-base", default="http://localhost:8000", help="API base URL (default: http://localhost:8000)")
    p.add_argument("--output-csv", default="report.csv", help="Output CSV path (default: report.csv)")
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


async def fetch_one(client: httpx.AsyncClient, api_base: str, code: str) -> dict:
    r = await client.get(f"{api_base}/api/v1/urls/{code}", timeout=15.0)
    if r.status_code != 200:
        return {"short_code": code, "status_code": r.status_code}
    data = r.json()
    return {
        "short_code": data["short_code"],
        "original_url": data["original_url"],
        "created_at": data["created_at"],
        "expires_at": data.get("expires_at"),
        "hit_count": data.get("hit_count", 0),
        "status_code": 200,
    }


async def main() -> None:
    args = parse_args()
    codes = load_codes(Path(args.codes_file))
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*(fetch_one(client, args.api_base, c) for c in codes))

    total_hits = sum(row.get("hit_count", 0) or 0 for row in results if row.get("status_code") == 200)
    ok = sum(1 for r in results if r.get("status_code") == 200)
    missing = sum(1 for r in results if r.get("status_code") != 200)

    print(json.dumps({"total_hits": total_hits, "codes_ok": ok, "codes_missing": missing}, indent=2))

    with open(args.output_csv, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["short_code", "original_url", "created_at", "expires_at", "hit_count", "status_code"])
        writer.writeheader()
        writer.writerows(results)
    print(f"Wrote detailed report to {args.output_csv}")


if __name__ == "__main__":
    asyncio.run(main())

