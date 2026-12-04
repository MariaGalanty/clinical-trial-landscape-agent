# Run summary: amyotrophic lateral sclerosis

- **Disease:** amyotrophic lateral sclerosis (web search term: ALS)
- **Trials:** 451 of 451 selected drug trials (interventional; BIOLOGICAL, COMBINATION_PRODUCT, DRUG, GENETIC; not placebo-only)
- **Model:** gpt-5.4-mini | handlers: summariser_v5_gpt-5.4-mini_low, trial_agent_v8_gpt-5.4-mini_low | code: 9a73872-dirty
- **Registry snapshot:** data\raw\als_studies_raw.json

### Status

| Status | Trials |
|---|---|
| Outcome found (`found`) | 248 (55%) |
| Ongoing (registry only, nothing newer found) (`ongoing`) | 53 (12%) |
| Outcome not found (`not_found`) | 150 (33%) |
| Invalid citations (`invalid_citation`) | 0 (0%) |

### By registry status

| Registry status | Trials | found | ongoing | not_found | invalid_citation |
|---|---|---|---|---|---|
| COMPLETED | 241 | 159 | 0 | 82 | 0 |
| TERMINATED | 47 | 26 | 0 | 21 | 0 |
| UNKNOWN | 42 | 12 | 0 | 30 | 0 |
| RECRUITING | 39 | 20 | 19 | 0 | 0 |
| ACTIVE_NOT_RECRUITING | 28 | 18 | 10 | 0 | 0 |
| NOT_YET_RECRUITING | 27 | 6 | 21 | 0 | 0 |
| WITHDRAWN | 18 | 2 | 0 | 16 | 0 |
| ENROLLING_BY_INVITATION | 6 | 3 | 3 | 0 | 0 |
| SUSPENDED | 3 | 2 | 0 | 1 | 0 |

### What each step achieved

- **Outcome found by the summariser** (registry-linked papers, PubMed by NCT number): 118
- **Web agent ran on:** 333 trials, average 1.8 pages read
- **Outcome found by the web agent:** 130 (39% of the trials it ran on)
- **Found trials backed by web pages only** (no paper): 129
- **Claims dropped by the citation check:** 3 (in 3 trials)

### Cost (OpenAI)

- **Total:** $5.15 ($0.011 per trial)
- summariser: $0.39
- web agent: $4.75
- Tavily credits are not included (see your Tavily dashboard).