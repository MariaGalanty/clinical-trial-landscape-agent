"""The per-trial chain: summariser first, then the web agent if the outcome is still unknown.

Shared by scripts/run_dev.py (dev trials) and scripts/run_all.py (all trials of a disease),
so both do exactly the same thing.
"""

from schemas import TrialSummary
from summarise import gather_abstracts, summarise_trial
from trial_agent import run_agent

NEEDS_AGENT = ("not_found", "ongoing")  # outcome not found yet -> try the web


def run_trial(row: dict, run_id: str, disease_term: str) -> tuple[TrialSummary, str]:
    """Run one trial through the chain. Returns (final summary, summariser's status).

    The agent's result replaces the summariser's only if it is "found"; otherwise the
    summariser's result is kept, with the agent's search note and number of fetches.
    """
    abstracts = gather_abstracts(row)
    summary = summarise_trial(row, abstracts, run_id)
    before = summary.status
    if summary.status not in NEEDS_AGENT:
        return summary, before

    print(f"{row['nct_id']}  {summary.status} -> running agent")
    try:
        agent_summary = run_agent(row, abstracts, run_id, disease_term)
    except Exception as e:  # network error, rate limit, ... -> keep the summariser's result
        print(f"  agent failed: {e!r}")
        return summary.model_copy(update={"search_note": f"Agent failed: {e!r}"}), before

    if agent_summary.status == "found":
        return agent_summary, before
    return (
        summary.model_copy(
            update={
                "search_note": agent_summary.search_note,
                "n_tool_calls": agent_summary.n_tool_calls,
            }
        ),
        before,
    )
