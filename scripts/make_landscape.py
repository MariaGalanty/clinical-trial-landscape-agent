"""Summary of a run + landscape.csv + landscape.md for one disease. No LLM, no API calls.

Usage:
  uv run python scripts/make_landscape.py "amyotrophic lateral sclerosis"
  uv run python scripts/make_landscape.py "amyotrophic lateral sclerosis" --trials data/interim/runs/chain_dev-....jsonl

Reads results/<disease>/trials.jsonl (written by run_all.py) and writes, in the same folder:
  run_summary.md   what the searches and the agent achieved, and what it cost
  landscape.csv    one row per trial
  landscape.md     readable report: summary + every trial with its cited claims
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from llm_log import LOG_PATH
from report import format_phase, registry_summary
from schemas import Source, TrialSummary

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATUS_ORDER = ["found", "ongoing", "not_found", "invalid_citation"]
STATUS_TITLES = {
    "found": "Outcome found",
    "ongoing": "Ongoing (registry only, nothing newer found)",
    "not_found": "Outcome not found",
    "invalid_citation": "Invalid citations",
}


def slugify(text: str) -> str:
    return "_".join(text.lower().split())


def source_link(s: Source, nct_id: str) -> str:
    """Markdown link for a cited source."""
    if s.kind == "pubmed":
        return f"[PMID {s.reference}](https://pubmed.ncbi.nlm.nih.gov/{s.reference}/)"
    if s.kind == "web":
        return f"[{s.reference}]({s.reference})"
    field = s.reference.removeprefix("registry:")
    tab = "?tab=results" if field == "results" else ""
    return f"[registry: {field}](https://clinicaltrials.gov/study/{nct_id}{tab})"


def step_of(t: TrialSummary) -> str:
    """Which step produced the final answer."""
    if t.handler.startswith("trial_agent"):
        return "web agent"
    if t.handler == "skipped_no_sources":
        return "nothing to summarise"
    return "summariser"


def cited_kinds(t: TrialSummary) -> set[str]:
    return {s.kind for c in t.claims for s in c.sources}


def agent_ran(t: TrialSummary) -> bool:
    return t.handler.startswith("trial_agent") or t.search_note is not None


# ------------------------------------------------------------------ summary

OUTCOME_ORDER = ["positive", "mixed", "negative", "no_efficacy_data"]


def load_outcomes(path: Path) -> dict[str, dict]:
    """Outcome labels from scripts/label_outcomes.py, by NCT ID ({} if not labelled yet)."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    return {r["nct_id"]: r for r in records if r.get("outcome")}


def outcome_summary(trials: list[TrialSummary], outcomes: dict[str, dict]) -> list[str]:
    """Markdown lines: outcome labels of the found trials."""
    if not outcomes:
        return []
    found = [t for t in trials if t.status == "found"]
    labelled = [outcomes[t.nct_id] for t in found if t.nct_id in outcomes]
    counts = Counter(o["outcome"] for o in labelled)
    kinds = Counter(o.get("primary_endpoint_kind") for o in labelled)
    met = Counter((o.get("primary_endpoint_kind"), o["primary_endpoint_met"]) for o in labelled)
    return [
        "",
        "### Outcome of the found trials (LLM label from the cited claims)",
        "",
        "| Outcome | Trials |",
        "|---|---|",
        *[f"| {o} | {counts[o]} |" for o in OUTCOME_ORDER],
        f"| not labelled | {len(found) - len(labelled)} |",
        "",
        "| Primary endpoint measures | Trials | met | not met | unclear |",
        "|---|---|---|---|---|",
        *[
            f"| {k} | {kinds[k]} | {met[k, 'yes']} | {met[k, 'no']} | {met[k, 'unclear']} |"
            for k in ("efficacy", "safety", "other")
        ],
    ]


def run_summary(trials: list[TrialSummary], meta: dict, outcomes: dict[str, dict] | None = None) -> list[str]:
    """Markdown lines: counts, what each step achieved, cost."""
    n = len(trials)
    status = Counter(t.status for t in trials)
    found = [t for t in trials if t.status == "found"]
    ran = [t for t in trials if agent_ran(t)]
    recovered = [t for t in found if t.handler.startswith("trial_agent")]
    web_only = [t for t in found if "web" in cited_kinds(t) and "pubmed" not in cited_kinds(t)]
    dropped = sum(len(t.dropped_claims) for t in trials)

    def pct(k: int) -> str:
        return f"{k} ({k / n:.0%})" if n else "0"

    lines = [
        "## Run summary",
        "",
        f"- **Disease:** {meta.get('disease', '?')} (web search term: {meta.get('search_term', '?')})",
        f"- **Trials:** {n} of {meta.get('n_trials_selected', '?')} selected drug trials "
        f"({meta.get('trial_filter', '?')})",
        f"- **Model:** {meta.get('model', '?')} | handlers: {meta.get('summariser_handler', '?')}, "
        f"{meta.get('agent_handler', '?')} | code: {meta.get('code_version', '?')}",
        f"- **Registry snapshot:** {meta.get('snapshot', '?')}",
        *[
            f"- **Re-run** {r['at'][:10]}: {r['n_trials']} trials ({r['selection']}) with "
            f"{r['summariser_handler']}, {r['agent_handler']}"
            for r in meta.get("reruns", [])
        ],
        "",
        "### Status",
        "",
        "| Status | Trials |",
        "|---|---|",
        *[f"| {STATUS_TITLES[s]} (`{s}`) | {pct(status[s])} |" for s in STATUS_ORDER],
        "",
        "### By registry status",
        "",
        "| Registry status | Trials | found | ongoing | not_found | invalid_citation |",
        "|---|---|---|---|---|---|",
    ]
    by_reg = Counter(t.overall_status for t in trials)
    for reg, k in by_reg.most_common():
        cells = [str(sum(1 for t in trials if t.overall_status == reg and t.status == s)) for s in STATUS_ORDER]
        lines.append(f"| {reg} | {k} | " + " | ".join(cells) + " |")

    steps = Counter(step_of(t) for t in found)
    lines += [
        "",
        "### What each step achieved",
        "",
        f"- **Outcome found by the summariser** (registry-linked papers, PubMed by NCT number): "
        f"{steps['summariser']}",
        f"- **Web agent ran on:** {len(ran)} trials, "
        f"average {sum(t.n_tool_calls for t in ran) / len(ran):.1f} pages read" if ran else "- **Web agent ran on:** 0 trials",
        f"- **Outcome found by the web agent:** {len(recovered)}"
        + (f" ({len(recovered) / len(ran):.0%} of the trials it ran on)" if ran else ""),
        f"- **Found trials backed by web pages only** (no paper): {len(web_only)}",
        f"- **Claims dropped by the citation check:** {dropped} "
        f"(in {sum(1 for t in trials if t.dropped_claims)} trials)",
    ]
    lines += outcome_summary(trials, outcomes or {})

    cost = run_costs(meta.get("run_id"))
    if cost:
        total = sum(cost.values())
        lines += [
            "",
            "### Cost (OpenAI)",
            "",
            f"- **Total:** ${total:.2f} (${total / n:.3f} per trial)" if n else f"- **Total:** ${total:.2f}",
            *[f"- {step}: ${c:.2f}" for step, c in sorted(cost.items())],
            "- Includes re-runs, and the first run of re-run trials. Tavily credits are not "
            "included (see your Tavily dashboard).",
        ]
    return lines


def run_costs(run_id: str | None) -> dict[str, float]:
    """OpenAI cost per step for this run, from the LLM log."""
    if not run_id or not LOG_PATH.is_file():
        return {}
    costs: Counter = Counter()
    with LOG_PATH.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["run_id"] == run_id or r["run_id"].startswith(f"{run_id}-rerun-"):
                step = "web agent" if r["handler"].startswith("trial_agent") else "summariser"
                costs[step] += r.get("cost_usd") or 0
    return dict(costs)


# ------------------------------------------------------------------ outputs

def write_csv(trials: list[TrialSummary], path: Path, outcomes: dict[str, dict]) -> None:
    columns = [
        "nct_id", "acronym", "brief_title", "drugs", "phase", "registry_status",
        "enrollment", "start_date", "completion_date", "primary_endpoint",
        "status", "outcome", "primary_endpoint_kind", "primary_endpoint_met", "outcome_reason",
        "stop_category", "n_claims", "n_sources_cited", "answered_by",
        "pages_read", "search_note",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for t in trials:
            o = outcomes.get(t.nct_id, {})
            w.writerow([
                t.nct_id, t.acronym or "", t.brief_title,
                "; ".join(d for d in t.interventions if "placebo" not in d.lower()),
                format_phase(t.phases), t.overall_status, t.enrollment_count or "",
                t.start_date or "", t.completion_date or "", t.primary_endpoint or "",
                t.status, o.get("outcome", ""), o.get("primary_endpoint_kind", ""),
                o.get("primary_endpoint_met", ""),
                o.get("reason", ""), t.stop_category or "", len(t.claims),
                len({s.reference for c in t.claims for s in c.sources}),
                step_of(t), t.n_tool_calls, t.search_note or "",
            ])


def trial_block(t: TrialSummary, outcome: dict | None = None) -> list[str]:
    title = f"{t.acronym}: {t.brief_title}" if t.acronym else t.brief_title
    lines = [
        f"### [{t.nct_id}](https://clinicaltrials.gov/study/{t.nct_id}) | {title}",
        "",
        registry_summary(t),
    ]
    if t.primary_endpoint:
        lines.append(f"Primary endpoint (registry): {t.primary_endpoint}")
    if t.stop_category:
        lines.append(f"Stop category: **{t.stop_category}**.")
    if outcome:
        lines.append(
            f"Outcome: **{outcome['outcome']}** ({outcome.get('primary_endpoint_kind', '?')} "
            f"primary endpoint, met: {outcome['primary_endpoint_met']}). {outcome['reason']}"
        )
    lines.append("")
    for c in t.claims:
        refs = ", ".join(source_link(s, t.nct_id) for s in c.sources)
        lines.append(f"- *{c.topic}*: {c.text} ({refs})")
    if t.search_note:
        lines += ["", f"> Search note: {t.search_note}"]
    lines.append("")
    return lines


def write_markdown(trials: list[TrialSummary], meta: dict, path: Path, outcomes: dict[str, dict]) -> None:
    lines = [
        f"# Clinical trial landscape: {meta.get('disease', '?')}",
        "",
        "Generated by the Clinical Trial Landscape Agent. Every claim cites the source it "
        "came from; trials without a source for their outcome are listed as not found rather "
        "than guessed. Search notes are the agent's own description of its search, not evidence. "
        "Outcome labels are an LLM's reading of the cited claims, not checked by hand.",
        "",
        *run_summary(trials, meta, outcomes),
        "",
    ]
    phase_key = lambda t: (format_phase(t.phases) or "zz", t.nct_id)  # noqa: E731
    for status in STATUS_ORDER:
        group = sorted((t for t in trials if t.status == status), key=phase_key)
        if not group:
            continue
        lines += [f"## {STATUS_TITLES[status]} ({len(group)})", ""]
        for t in group:
            lines += trial_block(t, outcomes.get(t.nct_id))
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Summary + landscape files for one disease.")
    parser.add_argument("disease", help='e.g. "amyotrophic lateral sclerosis"')
    parser.add_argument("--trials", type=Path, help="run file to use instead of results/<disease>/trials.jsonl")
    args = parser.parse_args()

    out_dir = PROJECT_ROOT / "results" / slugify(args.disease)
    trials_path = args.trials or out_dir / "trials.jsonl"
    meta_path = out_dir / "run_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    meta.setdefault("disease", args.disease)

    with trials_path.open(encoding="utf-8") as f:
        trials = [TrialSummary.model_validate_json(line) for line in f if line.strip()]
    if not meta.get("run_id") and trials:
        meta["run_id"] = trials[0].run_id  # e.g. a dev run file passed with --trials

    outcomes = load_outcomes(out_dir / "outcomes.jsonl")

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_lines = [f"# Run summary: {meta['disease']}", "", *run_summary(trials, meta, outcomes)[2:]]
    (out_dir / "run_summary.md").write_text("\n".join(summary_lines), encoding="utf-8")
    write_csv(trials, out_dir / "landscape.csv", outcomes)
    write_markdown(trials, meta, out_dir / "landscape.md", outcomes)

    print("\n".join(summary_lines))
    print(f"\nWritten to {out_dir}: run_summary.md, landscape.csv, landscape.md")


if __name__ == "__main__":
    main()
