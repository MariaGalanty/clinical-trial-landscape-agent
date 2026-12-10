"""Re-run some trials of a finished run through the chain, replacing their lines in trials.jsonl.

Usage:
  uv run python scripts/rerun_trials.py "amyotrophic lateral sclerosis" --with-results --limit 5
  uv run python scripts/rerun_trials.py "amyotrophic lateral sclerosis" --with-results
  uv run python scripts/rerun_trials.py "amyotrophic lateral sclerosis" --nct NCT04220021 NCT05151471
  uv run python scripts/rerun_trials.py "spinal muscular atrophy" --failed

  --with-results  trials that have results posted on ClinicalTrials.gov
  --nct           these trials only
  --failed        trials where the web agent failed (no API credits, network error, ...).
                  run_all.py saves those with the summariser's result, so it does not retry them.

Same chain as run_all.py: summariser first, web agent only if the outcome is still not found.
Resumable: trials already handled by the current summariser/agent version are skipped.
The old lines are replaced (git keeps the previous version: `git diff` shows what changed).

Makes real, billed calls: OpenAI (summariser + agent) and Tavily (agent, mostly cached).
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from chain import run_trial
from llm_log import LOG_PATH
from registry import flatten_study
from summarise import HANDLER as SUMMARISER_HANDLER
from summarise import MODEL
from trial_agent import HANDLER as AGENT_HANDLER

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def write_trials(path: Path, records: dict[str, str]) -> None:
    """Write all lines, then swap the file in: a crash never leaves half a file."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(line + "\n" for line in records.values()), encoding="utf-8")
    tmp.replace(path)


def run_cost(run_id: str) -> float:
    if not LOG_PATH.is_file():
        return 0.0
    with LOG_PATH.open(encoding="utf-8") as f:
        return sum(r.get("cost_usd") or 0 for r in map(json.loads, f) if r["run_id"] == run_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-run selected trials of a finished run.")
    parser.add_argument("disease", help='e.g. "amyotrophic lateral sclerosis"')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--with-results", action="store_true", help="trials with results posted in the registry")
    group.add_argument("--nct", nargs="+", help="these NCT IDs only")
    group.add_argument("--failed", action="store_true",
                       help="trials where the web agent failed (e.g. no API credits, network error)")
    parser.add_argument("--limit", type=int, help="re-run at most N trials now")
    args = parser.parse_args()

    out_dir = PROJECT_ROOT / "results" / "_".join(args.disease.lower().split())
    trials_path = out_dir / "trials.jsonl"
    meta_path = out_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta["model"] != MODEL:
        raise SystemExit(f"This run used {meta['model']}, the code now uses {MODEL}.")

    # Current results, by NCT ID, in file order (kept when writing back)
    with trials_path.open(encoding="utf-8") as f:
        records = {json.loads(line)["nct_id"]: line.rstrip("\n") for line in f if line.strip()}

    studies = json.loads((PROJECT_ROOT / meta["snapshot"]).read_text(encoding="utf-8"))
    rows = {r["nct_id"]: r for r in map(flatten_study, studies) if r["nct_id"] in records}

    if args.with_results:
        selected = [nct for nct in records if rows[nct]["results"]]
    elif args.failed:
        selected = [
            nct for nct in records
            if (json.loads(records[nct]).get("search_note") or "").startswith("Agent failed")
        ]
    else:
        unknown = [n for n in args.nct if n not in records]
        if unknown:
            raise SystemExit(f"Not in this run: {', '.join(unknown)}")
        selected = args.nct

    current = {SUMMARISER_HANDLER, AGENT_HANDLER}
    # Failed trials are re-run even on the current versions: their agent step never finished
    pending = selected if args.failed else [
        n for n in selected if json.loads(records[n])["handler"] not in current
    ]
    todo = pending[: args.limit]

    run_id = f"{meta['run_id']}-rerun-{datetime.now():%Y%m%d-%H%M%S}"
    print(
        f"{len(selected)} trials selected | {len(selected) - len(pending)} already on the current "
        f"versions | re-running {len(todo)} now ({SUMMARISER_HANDLER}, {AGENT_HANDLER})\n"
    )

    changes = []
    for n, nct in enumerate(todo, 1):
        old = json.loads(records[nct])
        try:
            summary, before = run_trial(rows[nct], run_id, meta["search_term"])
        except Exception as e:  # old line kept -> retried next time
            print(f"{nct}  FAILED: {e!r} (old result kept)\n")
            continue
        records[nct] = summary.model_dump_json()
        write_trials(trials_path, records)  # saved after every trial
        changes.append((nct, old["status"], summary.status))
        print(
            f"[{n}/{len(todo)}] {nct}  was {old['status']} -> now {summary.status}  "
            f"(summariser: {before}, agent ran: {summary.handler.startswith('trial_agent') or summary.n_tool_calls > 0})  "
            f"claims {len(old['claims'])} -> {len(summary.claims)}  cost so far ${run_cost(run_id):.2f}"
        )

    # Record the re-run in the run metadata
    if changes:
        meta.setdefault("reruns", []).append({
            "run_id": run_id,
            "at": datetime.now().isoformat(timespec="seconds"),
            "selection": "with posted registry results" if args.with_results
            else "agent failed" if args.failed else ", ".join(args.nct),
            "n_trials": len(changes),
            "summariser_handler": SUMMARISER_HANDLER,
            "agent_handler": AGENT_HANDLER,
        })
        meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")

    moved = [c for c in changes if c[1] != c[2]]
    print(f"\nRe-ran {len(changes)} trials, status changed for {len(moved)}:")
    for nct, old_status, new_status in moved:
        print(f"  {nct}: {old_status} -> {new_status}")
    print(f"Cost of this re-run: ${run_cost(run_id):.2f}")
    print(f'Next: uv run python scripts/make_landscape.py "{args.disease}"')


if __name__ == "__main__":
    main()
