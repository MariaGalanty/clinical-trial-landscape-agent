# Clinical Trial Landscape Agent

**Live demo:** https://clinical-trial-landscape.streamlit.app (static: results from earlier runs, no API key needed)

Give it a disease, and it goes through every drug trial registered for that
disease and writes a short, **cited** summary of what is known about each
trial's outcome: did the drug work, was it safe, why was the trial stopped, is
it still running. It then labels each outcome (positive, negative, mixed, or
no efficacy data) and builds a landscape report for the whole disease.

Every sentence points to the source it came from: a registry field, results
posted on ClinicalTrials.gov, a PubMed paper or a web page. If no source
supports an answer, the trial is marked `not_found` instead of guessed.

## Project status

> **Built for any disease, proven so far on one: ALS.**

- **Works for any disease.** The disease is a command-line argument and the
  registry data is downloaded automatically. The code and prompts are not tied
  to ALS: it appears in them only as an example.
- **Run end to end on ALS:** all 451 registered drug trials, for about $5.40 of
  OpenAI calls. The results are in
  [`results/amyotrophic_lateral_sclerosis/`](results/amyotrophic_lateral_sclerosis/).
- **Not yet hand-checked.** The citation check guarantees that every claim
  comes from a source fetched in the run. It does not guarantee that the claim
  reads that source correctly. A manual accuracy check is planned.
- **In the making:** a question-answering agent over the results, a web API
  and demo (FastAPI), and runs on more diseases.

## Why this matters

ClinicalTrials.gov lists every trial, but it often does not say **how a trial
ended**. Results end up scattered across journal papers, conference abstracts,
company press releases and news articles. Many stopped trials give only a
one-line reason ("sponsor decision", "recommended by the DSMB"), or none.

For a disease like ALS, with hundreds of drug trials and very few approved
treatments, this matters:

- **Researchers and drug developers** need to know which mechanisms were
  already tried, what failed and why, before designing the next trial.
- **Patients and advocates** want to know what happened to the trials they
  heard about, or took part in.
- **Failed and stopped trials** are the hardest to find out about, and the
  most useful to learn from.

Doing this by hand takes hours per trial. Asking an LLM directly is fast, but
it may confuse trials of the same drug, or produce plausible text with no
source behind it. This project combines both: an LLM reads and summarises,
while code decides what can be cited and checks every citation.

## Golden rule

> Every claim cites a source that was actually fetched in the same run.
> A wrong "found" is worse than an honest "not_found".

This rule is enforced in code, not only asked for in the prompt.

## Results for ALS

451 drug trials (interventional; drug, biological, genetic or combination
product; placebo-only arms excluded). Full report:
[`landscape.md`](results/amyotrophic_lateral_sclerosis/landscape.md), table:
[`landscape.csv`](results/amyotrophic_lateral_sclerosis/landscape.csv),
analysis with charts:
[`landscape_analysis.ipynb`](results/amyotrophic_lateral_sclerosis/landscape_analysis.ipynb).

| | Trials |
|---|---|
| **Outcome found, with a cited source** | **273 (61%)** |
| ... from papers or results posted in the registry | 176 |
| ... added by the web agent (35% of the 275 trials it searched) | 97 |
| Still running, nothing newer than the registry | 51 (11%) |
| Outcome not found | 127 (28%) |
| Claims dropped by the citation check | 1 |

**What the found outcomes say** (an LLM label from the cited claims, not
checked by hand):

| Outcome | Trials |
|---|---|
| Positive | 20 |
| Mixed | 10 |
| Negative | 71 |
| No efficacy data (mostly safety-only trials) | 172 |

Most early trials only test safety, so the fair comparison is the **130
trials whose primary endpoint measures efficacy**. Only **15 of them met it**,
which is in line with ALS being a field of many failed trials.

**Cost:** $5.44 of OpenAI calls for the whole disease (about $0.01 per trial),
most of it for the web agent. Tavily search credits come on top.

## Example

A real output for the phase 2a trial of ANX005 in ALS (NCT04569435). The
registry and PubMed had nothing about its results, so the web agent searched
the web and read a news article about the trial:

```text
NCT04569435  Phase 2 trial of ANX005. Registry dates: 2021-01 to 2024-04. Status: completed.
  - [results] In January 2023, preliminary data from 8 patients showed slowing or halting of
    ALS Functional Rating Scale-Revised decline during the first 12 weeks of treatment.
      sources: https://alsnewstoday.com/news/annexon-anx005-slows-als-progression-phase-2-study
  - [results] In January 2023, the 6 patients who stopped treatment after 12 weeks were reported
    to decline functionally over the following 12 weeks.
      sources: https://alsnewstoday.com/news/annexon-anx005-slows-als-progression-phase-2-study
```

## How it works

```text
disease
  -> ClinicalTrials.gov snapshot, one record per trial                 [code]
  -> keep the drug trials                                              [code]
  -> per trial:
       1. gather sources: registry fields, results posted in the
          registry, papers linked in the registry, PubMed search
          by NCT number                                                [code]
       2. summariser: cited claims from these sources only             [LLM]
       3. if the outcome is still not found: web agent                 [agent]
       + citation check after each step                                [code]
  -> one TrialSummary per trial (claims, sources, status, cost)
  -> outcome label per found trial: positive / negative / mixed /
     no efficacy data, from the cited claims only                      [LLM]
  -> landscape.csv, landscape.md, run summary                          [code]
every LLM call -> one line in a cost and latency log
```

### The summariser

Each source is given to the model with a label, such as
`[registry:why_stopped]`, `[registry:results]`, `[28872918]` (a PMID) or a URL.
The model returns claims, each listing the labels it relies on. It is told to
report outcomes only (results, safety, why a trial stopped, progress), each
fact once, and to use a paper only if it is clearly about **this** trial.

**Results posted on ClinicalTrials.gov** (111 of the ALS trials) are turned
into short text by code: the primary outcomes, the value per group, and the
statistical test and p-value when the sponsor posted one. For these trials the
answer usually comes straight from the registry, and the web agent is not
needed.

### The web agent

Built with LangGraph. It only runs for trials whose outcome is still unknown.

- **Code decides what to search.** The query is fixed by the trial's registry
  status, e.g. `NCT04569435 ALS results` for a completed trial or
  `NCT… ALS stopped` for a terminated one. Registry copies are excluded from
  the results (Tavily search).
- **The model decides what to read.** It sees the 10 results (title and
  snippet) and chooses which pages to fetch, one at a time, and when to stop.
- **Code sets the limits.** Only pages from the search results can be
  fetched, at most 5 per trial; then the graph goes straight to the final
  answer.
- **The agent explains itself.** It writes a short search note: what it found
  or could not find, and why. The note is kept for review and is never
  treated as evidence.

### The citation check

Done in code after every step:

- a claim survives only if every source it cites was actually given to the
  model in this run (a search snippet that was never fetched does not count);
- a claim with a bad or invented source is dropped and recorded, the others
  are kept;
- the trial status follows from the kept claims:

| Status | Meaning |
|---|---|
| `found` | a paper, a web page or results posted in the registry report the outcome: results or why the trial stopped (for ongoing trials, also progress news) |
| `ongoing` | the registry says the trial is still running, and no newer source was found |
| `not_found` | no source reports the outcome; other registry fields alone never count |
| `invalid_citation` | the model made claims, but none of them could be verified |

### The outcome label

For each trial with a found outcome, one small LLM call reads only the cited
claims and the registry's primary endpoint, and returns:

- **outcome**: positive (primary efficacy endpoint met), negative, mixed
  (primary not met but some benefit, or sources disagree) or no efficacy data;
- **what the primary endpoint measures**: efficacy, safety or other;
- **whether it was met**: yes, no or unclear;
- the claims the label is based on, checked in code.

Trials without a found outcome are not labelled: an unknown outcome is not the
same as "no efficacy data". A trial whose primary endpoint is safety is never
called positive, even if it met that endpoint.

### Design choices

- **A fixed chain, with one agent where it helps.** The pipeline is plain
  Python. The agent is used only for the hard trials, and its freedom is
  limited to choosing pages and when to stop.
- **Cheapest reliable source first.** Registry results and papers come
  before the web, so most trials never need the agent.
- **Everything is cached.** PubMed searches, abstracts, web searches and pages
  are saved to disk (web requests under hashed file names), so prompts can be
  changed and rerun without fetching or paying for sources again.
- **Costs are measured.** Every LLM call is logged with its tokens, cost and
  latency, using a dated price list so the same run always gives the same
  cost.
- **Runs are traceable and resumable.** Each run records the disease, the
  registry snapshot, the model, the prompt versions and the git commit. Long
  runs can be stopped and resumed, and single trials can be re-run after a
  change.
- **Evaluation set made before any output.** 40 ALS trials were labelled by
  hand before the pipeline existed, and split into a development set (used
  while writing prompts) and a test set (kept for final numbers). No
  evaluation results are reported yet.

## Run it for a disease

```bash
# 1. Cited summaries for every drug trial (billed: OpenAI + Tavily). Resumable.
uv run python scripts/run_all.py "amyotrophic lateral sclerosis" --term ALS --limit 20   # try a sample
uv run python scripts/run_all.py "amyotrophic lateral sclerosis" --term ALS              # the rest

# 2. Outcome labels for the trials with a found outcome (billed, cents)
uv run python scripts/label_outcomes.py "amyotrophic lateral sclerosis"

# 3. Landscape report and run summary (free, no API calls)
uv run python scripts/make_landscape.py "amyotrophic lateral sclerosis"
```

Use the full disease name as the first argument (registry search and folder
name) and the short name people write in news as `--term` (web searches).
Without `--term`, the full name is used for both. For example:
`run_all.py "huntington disease" --term Huntington`.

`scripts/rerun_trials.py` re-runs chosen trials after a change, e.g. all trials
with posted registry results.

## Tech stack

Python 3.12, uv, Pydantic, OpenAI (Responses API, structured outputs),
LangGraph and LangChain, Tavily, NCBI E-utilities (PubMed),
ClinicalTrials.gov API v2, pandas and matplotlib for the analysis.

## Repository layout

```text
src/        pipeline code
  registry.py      ClinicalTrials.gov fetch, flattening, drug-trial filter, posted results
  pubmed.py        PubMed search and abstract fetch, cached
  web.py           Tavily search and page extract, cached (hashed file names)
  schemas.py       Pydantic models: Source, Claim, TrialSummary, OutcomeLabel, ...
  summarise.py     summariser prompt, citation check, trial status
  trial_agent.py   the LangGraph web agent
  chain.py         one trial through the chain: summariser, then the agent if needed
  outcome.py       outcome label from the cited claims
  llm_log.py       cost and latency log
  report.py        text from templates (no LLM)
scripts/    scripts run by hand
  run_all.py         all drug trials of a disease (resumable)
  rerun_trials.py    re-run chosen trials
  label_outcomes.py  outcome labels
  make_landscape.py  landscape.csv, landscape.md, run_summary.md
  run_dev.py, show_run.py, ...  development helpers
results/    one folder per disease: trials, labels, report, analysis notebook
tests/      plain Python test scripts; saved PubMed XML in tests/fixtures/
eval/       frozen dev/test split and hand-made labels
config/     dated snapshot of LLM prices
docs/       the plan as PDF; notes from the first version in docs/archive/
PLAN.md     the original plan: scope, data models, evaluation
data/       downloaded data, caches and logs (not in git)
```

## Setup

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env    # then add your OpenAI and Tavily keys and an email for NCBI
uv run python tests/test_schemas.py
uv run python tests/test_pubmed.py   # downloads one PubMed record on first run
```

The tests are plain Python scripts with `assert`s and make no LLM calls.
Scripts that make real, billed OpenAI or Tavily calls say so in the docstring
at the top.

## Licence

MIT, see [LICENCE](LICENCE).
