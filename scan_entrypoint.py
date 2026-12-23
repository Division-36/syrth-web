"""Run one analysis from the command line, without the web server."""

from __future__ import annotations

import argparse
import json

from .pipeline import run_job


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyse one repository URL")
    parser.add_argument("repo_url")
    parser.add_argument("--ref", default=None)
    parser.add_argument("--token", default=None, help="read-only token for a private repository")
    parser.add_argument("--sarif", default=None, help="write the SARIF report here")
    args = parser.parse_args(argv)
    result = run_job(args.repo_url, args.ref, args.token)
    print(json.dumps(result.payload["summary"], indent=2))
    if args.sarif:
        from pathlib import Path

        Path(args.sarif).write_text(result.sarif, encoding="utf-8")
        print(f"SARIF written to {args.sarif}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
