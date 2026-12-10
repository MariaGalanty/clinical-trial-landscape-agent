"""Q&A data layer: one disease's results as SQL tables (DuckDB, in memory).

Reads what the pipeline already wrote to results/<disease>/. No LLM, no cost.
  trials: one row per trial (from landscape.csv: phase, status, outcome, drugs, ...)
  claims: one row per cited claim (from trials.jsonl), with a stable id "NCT...#n"
"""

import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def source_label(source: dict) -> str:
    """'PubMed 17980667', 'registry:results' or the URL of a web page."""
    if source["kind"] == "pubmed":
        return f"PubMed {source['reference']}"
    return source["reference"]


def load_claims(path: Path) -> pd.DataFrame:
    """Reads all claims of all trials in the file.
    One row per claim. Claims are numbered from 1 per trial, as in src/outcome.py"""
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            trial = json.loads(line)
            for n, claim in enumerate(trial["claims"], 1):
                rows.append(
                    {
                        "claim_id": f"{trial['nct_id']}#{n}",
                        "nct_id": trial["nct_id"],
                        "claim_no": n,
                        "topic": claim["topic"],
                        "text": claim["text"],
                        "source_kinds": " + ".join(
                            sorted({s["kind"] for s in claim["sources"]})
                        ),
                        "sources": " | ".join(
                            source_label(s) for s in claim["sources"]
                        ),
                    }
                )
    return pd.DataFrame(rows)


def connect(disease: str) -> duckdb.DuckDBPyConnection:
    """In-memory database with two tables for one disease, linked by nct_id.

    trials: one row per trial, read from landscape.csv. It is built by
        make_landscape.py from trials.jsonl + outcomes.jsonl, so it already has
        flat columns (phase, drugs) and the outcome labels. Used to count and filter.
    claims: one row per claim, read from trials.jsonl (the CSV only has n_claims).
        These are the statements the Q&A agent cites, by claim_id "NCT...#n".

    landscape.csv must be up to date: run make_landscape.py after re-runs or relabelling.
    """
    folder = RESULTS / disease
    if not (folder / "landscape.csv").exists():
        raise FileNotFoundError(f"No results for {disease!r} in {RESULTS}")

    con = duckdb.connect()  # in memory: nothing is written to disk
    tables = {
        "trials": pd.read_csv(folder / "landscape.csv"),
        "claims": load_claims(folder / "trials.jsonl"),
    }
    for name, df in tables.items():
        con.register("df", df)  # make the DataFrame visible to SQL ...
        con.execute(
            f"CREATE TABLE {name} AS SELECT * FROM df"
        )  # ... copy it into a table
        con.unregister("df")

    # Guardrail: the model's SQL may read these two tables and nothing else.
    # No files (e.g. read_csv('.env')), no URLs; and the setting cannot be changed back.
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")

    return con


def schema_text(con: duckdb.DuckDBPyConnection, max_values: int = 12) -> str:
    """Tables and columns, for the agent's prompt. Text columns with few, short
    values also list them, so the model writes 'Phase 3' and not 'PHASE3'."""
    lines = []
    for table in ("trials", "claims"):
        lines.append(f"Table {table}:")
        for name, dtype, *_ in con.execute(f"DESCRIBE {table}").fetchall():
            line = f"  {name} {dtype}"
            if dtype == "VARCHAR":
                values = [
                    v
                    for (v,) in con.execute(
                        f'SELECT DISTINCT "{name}" FROM {table} '
                        f'WHERE "{name}" IS NOT NULL LIMIT {max_values + 1}'
                    ).fetchall()
                ]
                if len(values) <= max_values and all(len(v) <= 40 for v in values):
                    line += " | values: " + "; ".join(sorted(values))
            lines.append(line)
    return "\n".join(lines)


if __name__ == "__main__":
    disease = sys.argv[1] if len(sys.argv) > 1 else "amyotrophic_lateral_sclerosis"
    con = connect(disease)
    print(schema_text(con))

    examples = {
        "Trials per phase and outcome": """
            SELECT phase, outcome, count(*) AS n
            FROM trials
            WHERE outcome IS NOT NULL
            GROUP BY phase, outcome
            ORDER BY phase, n DESC""",
        "Phase 3 trials that missed their primary endpoint": """
            SELECT nct_id, drugs, outcome
            FROM trials
            WHERE phase = 'Phase 3' AND primary_endpoint_met = 'no'""",
        "Claims about one drug (join of the two tables)": """
            SELECT c.claim_id, c.topic, c.text
            FROM claims c JOIN trials t USING (nct_id)
            WHERE t.drugs ILIKE '%tofersen%'""",
    }
    for title, sql in examples.items():
        print(f"\n--- {title}")
        print(con.sql(sql).df().to_string(index=False, max_colwidth=90))
