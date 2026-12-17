"""Command line: notes2crm generate | eval | report | link FILE --date YYYY-MM-DD."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="notes2crm", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate", help="write the fictional CRM and the synthetic notes to data/")
    sub.add_parser("eval", help="run every model on every note and write results/")
    sub.add_parser("report", help="recompute metrics from saved outputs (no API calls)")
    one = sub.add_parser("link", help="link one note file and print the proposal and the CRM changeset")
    one.add_argument("file", type=Path)
    one.add_argument("--date", required=True, help="meeting date, YYYY-MM-DD")
    one.add_argument("--model", default="gpt-4.1")
    args = parser.parse_args(argv)

    if args.cmd == "generate":
        from .generate import generate

        print(json.dumps(generate(), indent=2))
    elif args.cmd in ("eval", "report"):
        from .evaluate import rebuild, run_all, to_markdown

        print(to_markdown(run_all() if args.cmd == "eval" else rebuild()))
    else:
        from .agent import changeset, link
        from .common import DATA, LLM
        from .crm import CRM

        crm = CRM.load(DATA / "crm.json")
        out = link(args.file.read_text(encoding="utf-8"), args.date, crm, LLM(), args.model)
        out["changeset"] = changeset(out["proposal"], crm, args.file.name)
        print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
