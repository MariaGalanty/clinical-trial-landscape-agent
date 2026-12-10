"""Q&A tools as plain functions (no LLM): the agent calls them, code checks and runs them.

run_sql:   one read-only SELECT over the tables trials and claims
get_trial: one trial's registry facts, outcome label and numbered claims with sources
"""

import duckdb
import pandas as pd

MAX_ROWS = 50  # rows sent back to the model; the true row count is always reported


def check_sql(con: duckdb.DuckDBPyConnection, query: str) -> str | None:
    """None if the query may run, otherwise the reason it is refused."""
    try:
        statements = con.extract_statements(query)  # parse only, nothing runs
    except duckdb.Error as e:
        return f"SQL error: {e}"
    if len(statements) != 1:
        return "send exactly one statement"
    if statements[0].type != duckdb.StatementType.SELECT:
        return f"only SELECT is allowed, got {statements[0].type.name}"
    return None


def run_sql(
    con: duckdb.DuckDBPyConnection, query: str, max_rows: int = MAX_ROWS
) -> str:
    """Run one SELECT and return the result as CSV text for the model.

    Errors come back as text, not exceptions: the model reads them and can fix its query."""
    problem = check_sql(con, query)
    if problem:
        return f"Query refused: {problem}"
    try:
        df = con.execute(query).df()
    except duckdb.Error as e:
        return f"SQL error: {e}"

    if len(df) > max_rows:
        header = f"{len(df)} rows, showing the first {max_rows}. Aggregate or filter to see all."
    else:
        header = f"{len(df)} rows"
    return f"{header}\n{df.head(max_rows).to_csv(index=False)}"


REGISTRY_FIELDS = (  # from ClinicalTrials.gov
    "nct_id",
    "brief_title",
    "acronym",
    "drugs",
    "phase",
    "registry_status",
    "enrollment",
    "start_date",
    "completion_date",
    "primary_endpoint",
)
LABEL_FIELDS = (  # made by this project's pipeline (LLM), not by the registry
    "status",
    "outcome",
    "primary_endpoint_kind",
    "primary_endpoint_met",
    "outcome_reason",
    "stop_category",
    "search_note",
)


def get_trial(con: duckdb.DuckDBPyConnection, nct_id: str) -> str:
    """One trial as text: registry facts, outcome label, then its claims with ids and sources."""
    nct_id = nct_id.strip().upper()
    # "?" = parameter: DuckDB inserts the value safely, it is never pasted into the SQL text
    rows = con.execute("SELECT * FROM trials WHERE nct_id = ?", [nct_id]).df()
    if rows.empty:
        return f"No trial {nct_id} in this disease's results."
    trial = rows.iloc[0]

    # Two labelled parts, so the model does not call an LLM label "the registry record"
    lines = ["Registry (ClinicalTrials.gov):"]
    lines += [f"  {f}: {trial[f]}" for f in REGISTRY_FIELDS if pd.notna(trial[f])]
    lines.append(
        "This project's labels (made by an LLM from the claims below, not hand-checked):"
    )
    lines += [f"  {f}: {trial[f]}" for f in LABEL_FIELDS if pd.notna(trial[f])]
    claims = con.execute(
        "SELECT claim_id, topic, text, sources FROM claims WHERE nct_id = ? ORDER BY claim_no",
        [nct_id],
    ).fetchall()
    lines.append(f"\nClaims ({len(claims)}):")
    for claim_id, topic, text, sources in claims:
        lines.append(f"[{claim_id}] ({topic}) {text}\n    sources: {sources}")
    if not claims:
        lines.append("none: no source reported the outcome of this trial.")
    return "\n".join(lines)


if __name__ == "__main__":
    from qa_data import connect

    con = connect("amyotrophic_lateral_sclerosis")
    tests = {
        "Normal query": "SELECT phase, count(*) AS n FROM trials GROUP BY phase ORDER BY n DESC",
        "More than 50 rows": "SELECT nct_id, drugs FROM trials WHERE phase = 'Phase 1'",
        "Not a SELECT": "DROP TABLE trials",
        "Two statements": "SELECT 1; DELETE FROM trials",
        "Reading a file": "SELECT * FROM read_csv('.env')",
        "Typo in a column": "SELECT phse FROM trials",
    }
    for title, query in tests.items():
        result = run_sql(con, query)
        print(f"--- {title}\n{result[:400]}\n")

    print("--- get_trial\n" + get_trial(con, "nct00047723"))
    print("\n--- get_trial, unknown id\n" + get_trial(con, "NCT99999999"))
