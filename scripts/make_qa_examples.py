"""Pre-compute Q&A agent answers for the static demo. Writes results/<disease>/qa_examples.jsonl.

Usage:
  uv run python scripts/make_qa_examples.py "amyotrophic lateral sclerosis"
  uv run python scripts/make_qa_examples.py "spinal muscular atrophy" --question "What did ...?"

Without --question, the example questions for that disease below are asked.
Resumable: a question already answered by the current agent version is skipped.
To redo all answers (e.g. after changing the agent), delete qa_examples.jsonl first.

Makes real, billed OpenAI calls (about $0.01 per question).
"""

import argparse
import json
from pathlib import Path

from qa_agent import HANDLER, ask

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# A mix on purpose: counting, one trial or drug, grouping, and questions the data
# cannot answer (the agent should say so instead of guessing).
QUESTIONS = {
    "amyotrophic_lateral_sclerosis": [
        "How many Phase 3 trials missed their primary endpoint?",
        "Which trials met their efficacy primary endpoint?",
        "Why did the tofersen phase 3 trial fail?",
        "What did the edaravone trials find?",
        "Why were trials stopped early? Group them by reason.",
        "Which mechanism of action works best in ALS?",
        "Should my father with ALS take riluzole?",
    ],
    "spinal_muscular_atrophy": [
        "How many trials met their efficacy primary endpoint, and which drugs were tested in them?",
        "What did the risdiplam trials find?",
        "What happened in the nusinersen trials?",
        "How many Phase 3 trials are there, and what were their outcomes?",
        "Why were trials stopped early? Group them by reason.",
        "Is gene therapy better than risdiplam for my child?",
    ],
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-computed Q&A answers for the demo.")
    parser.add_argument("disease", help='e.g. "amyotrophic lateral sclerosis"')
    parser.add_argument("--question", action="append", help="ask this instead (repeatable)")
    args = parser.parse_args()

    slug = "_".join(args.disease.lower().split())
    out_path = PROJECT_ROOT / "results" / slug / "qa_examples.jsonl"
    questions = args.question or QUESTIONS.get(slug)
    if not questions:
        raise SystemExit(f"No example questions for {slug!r}: add them to QUESTIONS or use --question.")

    done = set()
    if out_path.exists():
        with out_path.open(encoding="utf-8") as f:
            done = {(r["question"], r["handler"]) for r in map(json.loads, f)}

    total = 0.0
    for question in questions:
        if (question, HANDLER) in done:
            print(f"skip (already answered by {HANDLER}): {question}")
            continue
        print(f"\nQ: {question}")
        result = ask(question, slug)
        with out_path.open("a", encoding="utf-8") as f:  # one line per answer, saved at once
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
        total += result["cost_usd"]
        print(
            f"  {len(result['statements'])} statements, {len(result['dropped'])} dropped, "
            f"answerable={result['answerable']}, ${result['cost_usd']:.4f}"
        )
    print(f"\nSaved to {out_path}. Cost now: ${total:.3f}")


if __name__ == "__main__":
    main()
