# Run summary: amyotrophic lateral sclerosis

- **Disease:** amyotrophic lateral sclerosis (web search term: ALS)
- **Trials:** 451 of 451 selected drug trials (interventional; BIOLOGICAL, COMBINATION_PRODUCT, DRUG, GENETIC; not placebo-only)
- **Model:** gpt-5.4-mini | handlers: summariser_v5_gpt-5.4-mini_low, trial_agent_v8_gpt-5.4-mini_low | code: 9a73872-dirty
- **Registry snapshot:** data\raw\als_studies_raw.json
- **Re-run** 2026-12-08: 5 trials (with posted registry results) with summariser_v6_gpt-5.4-mini_low, trial_agent_v9_gpt-5.4-mini_low
- **Re-run** 2026-12-08: 106 trials (with posted registry results) with summariser_v6_gpt-5.4-mini_low, trial_agent_v9_gpt-5.4-mini_low

### Status

| Status | Trials |
|---|---|
| Outcome found (`found`) | 273 (61%) |
| Ongoing (registry only, nothing newer found) (`ongoing`) | 51 (11%) |
| Outcome not found (`not_found`) | 127 (28%) |
| Invalid citations (`invalid_citation`) | 0 (0%) |

### By registry status

| Registry status | Trials | found | ongoing | not_found | invalid_citation |
|---|---|---|---|---|---|
| COMPLETED | 241 | 176 | 0 | 65 | 0 |
| TERMINATED | 47 | 32 | 0 | 15 | 0 |
| UNKNOWN | 42 | 12 | 0 | 30 | 0 |
| RECRUITING | 39 | 20 | 19 | 0 | 0 |
| ACTIVE_NOT_RECRUITING | 28 | 20 | 8 | 0 | 0 |
| NOT_YET_RECRUITING | 27 | 6 | 21 | 0 | 0 |
| WITHDRAWN | 18 | 2 | 0 | 16 | 0 |
| ENROLLING_BY_INVITATION | 6 | 3 | 3 | 0 | 0 |
| SUSPENDED | 3 | 2 | 0 | 1 | 0 |

### What each step achieved

- **Outcome found by the summariser** (registry-linked papers, PubMed by NCT number): 176
- **Web agent ran on:** 275 trials, average 1.7 pages read
- **Outcome found by the web agent:** 97 (35% of the trials it ran on)
- **Found trials backed by web pages only** (no paper): 97
- **Claims dropped by the citation check:** 1 (in 1 trials)

### Outcome of the found trials (LLM label from the cited claims)

| Outcome | Trials |
|---|---|
| positive | 20 |
| mixed | 10 |
| negative | 71 |
| no_efficacy_data | 172 |
| not labelled | 0 |

| Primary endpoint measures | Trials | met | not met | unclear |
|---|---|---|---|---|
| efficacy | 130 | 15 | 68 | 47 |
| safety | 117 | 46 | 2 | 69 |
| other | 26 | 5 | 5 | 16 |

### Cost (OpenAI)

- **Total:** $5.44 ($0.012 per trial)
- summariser: $0.67
- web agent: $4.78
- Includes re-runs, and the first run of re-run trials. Tavily credits are not included (see your Tavily dashboard).