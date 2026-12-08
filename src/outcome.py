"""Outcome label (positive / negative / mixed / no_efficacy_data) for trials with a found outcome.

Uses only the trial's cited claims: no new searches. Trials without a found outcome
are not labelled (their outcome is unknown, which is not the same as no_efficacy_data).
"""

from dotenv import find_dotenv, load_dotenv
from openai import OpenAI

from llm_log import logged_call
from schemas import OutcomeLabel

load_dotenv(find_dotenv())

MODEL = "gpt-5.4-mini"
REASONING_EFFORT = "low"
HANDLER = f"outcome_v2_{MODEL}_{REASONING_EFFORT}"  # v2: primary_endpoint_kind

INSTRUCTIONS = """You label the outcome of one clinical trial, using ONLY the numbered claims given.

Labels:
- positive: the primary efficacy endpoint was met (statistically significant benefit).
- negative: the primary efficacy endpoint was not met, the drug did worse than control,
  or the trial was stopped for futility or lack of efficacy.
- mixed: the primary endpoint was not met but a pre-specified secondary endpoint or subgroup
  showed benefit, or the sources disagree.
- no_efficacy_data: the claims report no efficacy result. For example a safety-only Phase 1
  trial ("safe and well tolerated" is not efficacy), only pharmacokinetics or biomarkers,
  or a trial stopped for business, enrolment or safety reasons before efficacy was measured.

Rules:
- Judge by the PRIMARY endpoint given in the registry. Press releases often call results
  "positive" when only a secondary endpoint was met: that is mixed, not positive.
- primary_endpoint_kind: what the registry's primary endpoint measures: "efficacy"
  (e.g. ALSFRS-R, survival, muscle strength, breathing), "safety" (adverse events,
  tolerability, lab values, vital signs) or "other" (e.g. pharmacokinetics, biomarkers,
  feasibility). If it measures both efficacy and safety, use "efficacy".
- A trial whose primary endpoint is safety or other has no efficacy result for its
  primary endpoint: label it no_efficacy_data, even if exploratory efficacy trends are
  reported. Mention such trends in the reason.
- primary_endpoint_met: whether the primary endpoint (of whatever kind) was met.
  "yes" or "no" only if a claim says so; otherwise "unclear".
- If the primary endpoint is not reported but the claims clearly report a benefit or no
  benefit, label positive or negative and set primary_endpoint_met to "unclear".
- claim_ids: the numbers of the claims your label is based on. Never use outside knowledge.
- reason: one sentence."""

client = OpenAI()  # reads OPENAI_API_KEY from .env


def trial_text(trial: dict) -> str:
    """The prompt: a few registry facts + numbered claims."""
    lines = [
        f"Trial: {trial['nct_id']} | {trial['brief_title']}",
        f"Phase: {', '.join(trial['phases']) or 'none'} | Registry status: {trial['overall_status']}",
        f"Primary endpoint (registry): {trial.get('primary_endpoint') or 'not given'}",
        f"Stop category: {trial.get('stop_category') or 'none'}",
        "",
        "Claims:",
    ]
    for i, claim in enumerate(trial["claims"], 1):
        lines.append(f"[{i}] ({claim['topic']}) {claim['text']}")
    return "\n".join(lines)


def label_trial(trial: dict, run_id: str) -> dict:
    """One LLM call -> outcome record. Claim numbers are checked in code."""
    response = logged_call(
        lambda: client.responses.parse(
            model=MODEL,
            instructions=INSTRUCTIONS,
            input=trial_text(trial),
            text_format=OutcomeLabel,
            reasoning={"effort": REASONING_EFFORT},
        ),
        provider="openai",
        model=MODEL,
        handler=HANDLER,
        nct_id=trial["nct_id"],
        run_id=run_id,
    )
    label = response.output_parsed
    record = {"nct_id": trial["nct_id"], "handler": HANDLER, "run_id": run_id}

    if label is None:  # refused or cut off
        return record | {"outcome": None, "note": "no answer from the model"}

    # Same idea as the citation check: keep only claim numbers that exist
    valid = [i for i in label.claim_ids if 1 <= i <= len(trial["claims"])]
    if not valid:
        return record | {"outcome": None, "note": f"no valid claim ids: {label.claim_ids}"}

    return record | label.model_dump() | {"claim_ids": valid}
