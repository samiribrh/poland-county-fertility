"""Search the BDL variable catalogue (helper used once to pin IDs in src/config.py).

Usage:
    python scripts/00_find_variables.py search "live births" [--level 5]
    python scripts/00_find_variables.py subject P2137
    python scripts/00_find_variables.py subjects "population by"
    python scripts/00_find_variables.py check 59 [--year 2023]   # coverage at county level
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

from src.bdl_client import BDLClient
from src.config import COUNTY_LEVEL, RAW_DIR


def show_variables(rows: list[dict], min_level: int) -> None:
    for r in rows:
        if r.get("level", 0) >= min_level:
            names = " | ".join(str(r.get(k)) for k in ("n1", "n2", "n3", "n4", "n5") if r.get(k))
            print(f"{r['id']:>8}  {r.get('subjectId')}  lvl{r.get('level')}  {names}  [{r.get('measureUnitName')}]")


def main() -> None:
    load_dotenv()
    client = BDLClient(os.getenv("BDL_API_KEY"), RAW_DIR / "catalogue")
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["search", "subject", "subjects", "check"])
    parser.add_argument("term")
    parser.add_argument("--level", type=int, default=COUNTY_LEVEL)
    parser.add_argument("--year", type=int, default=2023)
    args = parser.parse_args()

    if args.mode == "search":
        show_variables(client.get_all_pages("variables/search", {"name": args.term}), args.level)
    elif args.mode == "subject":
        show_variables(client.get_all_pages("variables", {"subject-id": args.term}), args.level)
    elif args.mode == "subjects":
        for r in client.get_all_pages("subjects/search", {"name": args.term}):
            print(f"{r['id']:>6}  levels={r.get('levels')}  {r['name']}")
    else:
        rows = client.get_all_pages(f"data/by-variable/{args.term}",
                                    {"unit-level": COUNTY_LEVEL, "year": [2002, 2012, args.year]})
        per_year: dict[str, int] = {}
        for unit in rows:
            for v in unit["values"]:
                per_year[v["year"]] = per_year.get(v["year"], 0) + 1
        print(f"variable {args.term}: {len(rows)} county units; values per year {dict(sorted(per_year.items()))}")


if __name__ == "__main__":
    main()
