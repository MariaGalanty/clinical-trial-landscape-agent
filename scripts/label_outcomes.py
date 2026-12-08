"""Label the outcome of every trial with a found outcome. Writes results/<disease>/outcomes.jsonl.

Usage:
  uv run python scripts/label_outcomes.py "amyotrophic lateral sclerosis" --limit 10
  uv run python scripts/label_outcomes.py "amyotrophic lateral sclerosis"

Only trials with status "found" are labelled; the others are left out (outcome unknown).
Resumable: trials already in outcomes.jsonl are skipped. A failed trial is retried next time.
To relabel everything (e.g. after changing the prompt), delete outcomes.jsonl first.

Makes real, billed OpenAI calls (one small call per trial).
"""

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from llm_log import LOG_PATH
from outcome import HANDLER, label_trial

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def run_cost(run_id: str) -> float:
    if not LOG_PATH.is_file():
        return 0.0
    with LOG_PATH.open(encoding="utf-8") as f:
        return sum(
            r.get("cost_usd") or 0 for r in map(json.loads, f) if r["run_id"] == run_id
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Outcome labels for trials with a found outcome.")
    parser.add_argument("disease", help='e.g. "amyotrophic lateral sclerosis"')
    parser.add_argument("--limit", type=int, help="label at most N trials now")
    args = parser.parse_args()

    out_dir = PROJECT_ROOT / "results" / "_".join(args.disease.lower().split())
    out_path = out_dir / "outcomes.jsonl"

    with (out_dir / "trials.jsonl").open(encoding="utf-8") as f:
        trials = [json.loads(line) for line in f if line.strip()]
    found = [t for t in trials if t["status"] == "found"]

    done = set()
    if out_path.is_file():
        with out_path.open(encoding="utf-8") as f:
            existing = [json.loads(line) for line in f if line.strip()]
        old = {r["handler"] for r in existing} - {HANDLER}
        if old:  # don't mix labels from two prompt versions in one file
            raise SystemExit(
                f"{out_path} has labels from {', '.join(sorted(old))}; the code is now {HANDLER}.\n"
                f"Delete the file to relabel everything with the new version."
            )
        done = {r["nct_id"] for r in existing}
    todo = [t for t in found if t["nct_id"] not in done][: args.limit]

    run_id = f"outcomes-{datetime.now():%Y%m%d-%H%M%S}"
    print(
        f"{len(found)} found trials | {len(done)} already labelled | "
        f"labelling {len(todo)} now ({HANDLER})\n"
    )

    labels: Counter = Counter()
    with out_path.open("a", encoding="utf-8") as f:
        for n, trial in enumerate(todo, 1):
            try:
                record = label_trial(trial, run_id)
            except Exception as e:  # not saved -> retried next time
                print(f"{trial['nct_id']}  FAILED: {e!r}")
                continue
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            labels[record["outcome"]] += 1
            print(
                f"[{n}/{len(todo)}] {trial['nct_id']}  {record['outcome']}  "
                f"(primary endpoint: {record.get('primary_endpoint_kind', '-')}, "
                f"met: {record.get('primary_endpoint_met', '-')})\n"
                f"    {record.get('reason') or record.get('note')}"
            )

    print(f"\nThis run: {dict(labels)} | cost ${run_cost(run_id):.3f}")
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    main()
