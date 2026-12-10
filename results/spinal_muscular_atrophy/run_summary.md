# Run summary: spinal muscular atrophy

- **Disease:** spinal muscular atrophy (web search term: SMA)
- **Trials:** 103 of 103 selected drug trials (interventional; BIOLOGICAL, COMBINATION_PRODUCT, DRUG, GENETIC; not placebo-only)
- **Model:** gpt-5.4-mini | handlers: summariser_v6_gpt-5.4-mini_low, trial_agent_v9_gpt-5.4-mini_low | code: v0.2-3-g49677b8-dirty
- **Registry snapshot:** data\raw\spinal_muscular_atrophy_studies_raw.json

### Status

| Status | Trials |
|---|---|
| Outcome found (`found`) | 68 (66%) |
| Ongoing (registry only, nothing newer found) (`ongoing`) | 15 (15%) |
| Outcome not found (`not_found`) | 20 (19%) |
| Invalid citations (`invalid_citation`) | 0 (0%) |

### By registry status

| Registry status | Trials | found | ongoing | not_found | invalid_citation |
|---|---|---|---|---|---|
| COMPLETED | 56 | 45 | 0 | 11 | 0 |
| RECRUITING | 14 | 6 | 8 | 0 | 0 |
| ACTIVE_NOT_RECRUITING | 13 | 9 | 4 | 0 | 0 |
| TERMINATED | 8 | 5 | 0 | 3 | 0 |
| UNKNOWN | 5 | 1 | 0 | 4 | 0 |
| NOT_YET_RECRUITING | 3 | 1 | 2 | 0 | 0 |
| WITHDRAWN | 2 | 0 | 0 | 2 | 0 |
| ENROLLING_BY_INVITATION | 2 | 1 | 1 | 0 | 0 |

### What each step achieved

- **Outcome found by the summariser** (registry-linked papers, PubMed by NCT number): 46
- **Web agent ran on:** 57 trials, average 1.5 pages read
- **Outcome found by the web agent:** 22 (39% of the trials it ran on)
- **Found trials backed by web pages only** (no paper): 22
- **Claims dropped by the citation check:** 0 (in 0 trials)

### Outcome of the found trials (LLM label from the cited claims)

| Outcome | Trials |
|---|---|
| positive | 16 |
| mixed | 6 |
| negative | 7 |
| no_efficacy_data | 39 |
| not labelled | 0 |

| Primary endpoint measures | Trials | met | not met | unclear |
|---|---|---|---|---|
| efficacy | 36 | 14 | 5 | 17 |
| safety | 25 | 4 | 0 | 21 |
| other | 7 | 1 | 0 | 6 |

### Cost (OpenAI)

- **Total:** $0.86 ($0.008 per trial)
- summariser: $0.17
- web agent: $0.69
- Includes re-runs, and the first run of re-run trials. Tavily credits are not included (see your Tavily dashboard).