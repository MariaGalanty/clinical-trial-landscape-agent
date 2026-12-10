"""Run the chain on every drug trial for one disease. Saves results/<disease>/trials.jsonl.

Usage:
  uv run python scripts/run_all.py "amyotrophic lateral sclerosis" --term ALS --limit 20
  uv run python scripts/run_all.py "amyotrophic lateral sclerosis" --term ALS

  --term      short name used in web searches, e.g. ALS (default: the disease name)
  --limit N   run at most N trials now (try a sample first)
  --snapshot  registry snapshot to use; if the file does not exist, it is downloaded
              from ClinicalTrials.gov and saved there
              (default: data/raw/<disease>_studies_raw.json)
  --exclude   ignore conditions containing these words, e.g. --exclude bulbar kennedy
              (Kennedy's disease is "spinal and bulbar muscular atrophy", not SMA)

Only trials whose listed conditions name the disease are kept (registry.names_disease):
the registry search also returns related diseases. Runs started before this filter
existed keep their original selection.

Resumable: trials already in trials.jsonl are skipped, so re-running the same command
continues where it stopped. A trial that fails is not saved and is retried next time.

Makes real, billed calls: OpenAI (summariser + agent) and Tavily (agent).
"""

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from chain import run_trial
from llm_log import LOG_PATH
from registry import DRUG_TYPES, fetch_all_studies, flatten_study, is_drug_trial, names_disease
from report import print_summary
from summarise import HANDLER as SUMMARISER_HANDLER
from summarise import MODEL
from trial_agent import HANDLER as AGENT_HANDLER

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def slugify(text: str) -> str:
    """'Amyotrophic Lateral Sclerosis' -> 'amyotrophic_lateral_sclerosis' (for folder names)."""
    return "_".join(text.lower().split())


def git_commit() -> str:
    """Short hash of the current commit, so a run can be traced back to its code."""
    try:
        out = subprocess.run(
            ["git", "describe", "--tags", "--always", "--dirty"],
            capture_output=True, text=True, cwd=PROJECT_ROOT,
        )
        return out.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def load_studies(disease: str, snapshot: Path) -> list[dict]:
    """Registry studies for the disease: from the snapshot file, or downloaded and saved."""
    if snapshot.is_file():
        print(f"Registry snapshot: {snapshot}")
        return json.loads(snapshot.read_text(encoding="utf-8"))
    print(f"No snapshot at {snapshot}: downloading '{disease}' from ClinicalTrials.gov")
    studies = fetch_all_studies(disease)
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot.write_text(json.dumps(studies, ensure_ascii=False), encoding="utf-8")
    snapshot.with_suffix(".meta.json").write_text(
        json.dumps(
            {"query": disease, "fetched_at": datetime.now(timezone.utc).isoformat(),
             "n_studies": len(studies)},
            indent=1,
        ),
        encoding="utf-8",
    )
    return studies


def run_cost(run_id: str) -> float:
    """OpenAI cost of this run so far, from the LLM log."""
    if not LOG_PATH.is_file():
        return 0.0
    with LOG_PATH.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    return sum(r.get("cost_usd") or 0 for r in records if r["run_id"] == run_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the chain on every drug trial for a disease.")
    parser.add_argument("disease", help='e.g. "amyotrophic lateral sclerosis"')
    parser.add_argument("--term", help="short name used in web searches, e.g. ALS")
    parser.add_argument("--limit", type=int, help="run at most N trials now")
    parser.add_argument("--snapshot", type=Path, help="registry snapshot file")
    parser.add_argument("--exclude", nargs="*", default=[], help="ignore conditions with these words")
    args = parser.parse_args()

    slug = slugify(args.disease)
    term = args.term or args.disease
    snapshot = args.snapshot or PROJECT_ROOT / "data" / "raw" / f"{slug}_studies_raw.json"
    out_dir = PROJECT_ROOT / "results" / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    trials_path = out_dir / "trials.jsonl"
    meta_path = out_dir / "run_meta.json"

    old_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else None

    # 1. Select the drug trials whose conditions name the disease. New runs always filter;
    #    a run started before the filter existed (no condition_filter in its meta) is left as it was.
    condition_filter = (
        {"term": term, "exclude": args.exclude} if old_meta is None else old_meta.get("condition_filter")
    )
    rows = [r for r in (flatten_study(s) for s in load_studies(args.disease, snapshot)) if is_drug_trial(r)]
    if condition_filter is not None:
        n_drug = len(rows)
        rows = [
            r for r in rows
            if names_disease(r, args.disease, condition_filter["term"], condition_filter["exclude"])
        ]
        print(f"{n_drug - len(rows)} of {n_drug} drug trials dropped: their conditions do not name the disease")

    # 2. Skip trials already done (resume)
    done = set()
    if trials_path.is_file():
        with trials_path.open(encoding="utf-8") as f:
            done = {json.loads(line)["nct_id"] for line in f if line.strip()}
    todo = [r for r in rows if r["nct_id"] not in done]
    if args.limit is not None:
        todo = todo[: args.limit]

    # 3. Run metadata: written on the first run, checked and updated when resuming
    now = datetime.now(timezone.utc).isoformat()
    if old_meta is not None:
        meta = old_meta
        if meta["model"] != MODEL:
            raise SystemExit(
                f"This run used {meta['model']}, the code now uses {MODEL}. "
                f"Finish it with the same model, or start a new run in a new folder."
            )
    else:
        meta = {
            "disease": args.disease,
            "search_term": term,
            "run_id": f"{slug}-{datetime.now():%Y%m%d-%H%M%S}",
            "started_at": now,
            "snapshot": str(snapshot.relative_to(PROJECT_ROOT) if snapshot.is_relative_to(PROJECT_ROOT) else snapshot),
            "trial_filter": f"interventional; {', '.join(sorted(DRUG_TYPES))}; not placebo-only",
            "condition_filter": condition_filter,  # conditions must name the disease or term
            "model": MODEL,
        }
    meta.update(
        n_trials_selected=len(rows),
        summariser_handler=SUMMARISER_HANDLER,
        agent_handler=AGENT_HANDLER,
        code_version=git_commit(),
        last_resumed_at=now,
    )
    meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    run_id = meta["run_id"]

    print(
        f"{args.disease}: {len(rows)} drug trials | {len(done)} already done | "
        f"running {len(todo)} now | run_id {run_id}\n"
    )

    # 4. Run, saving each trial as soon as it is finished
    failed = []
    with trials_path.open("a", encoding="utf-8") as f:
        for n, row in enumerate(todo, 1):
            try:
                summary, before = run_trial(row, run_id, term)
            except Exception as e:  # not saved -> retried on the next run
                print(f"{row['nct_id']}  FAILED: {e!r} (will be retried next time)\n")
                failed.append(row["nct_id"])
                continue
            f.write(summary.model_dump_json() + "\n")
            f.flush()
            print(
                f"[{len(done) + n}/{len(rows)}] {summary.nct_id}  {before} -> {summary.status}  "
                f"claims={len(summary.claims)}  cost so far ${run_cost(run_id):.2f}"
            )
            print_summary(summary)
            print()

    print(f"Saved: {trials_path}")
    print(f"OpenAI cost of this run so far: ${run_cost(run_id):.2f}")
    if failed:
        print(f"{len(failed)} trials failed and will be retried next time: {', '.join(failed)}")
    print(f'Next: uv run python scripts/make_landscape.py "{args.disease}"')


if __name__ == "__main__":
    main()
