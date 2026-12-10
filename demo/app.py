"""Static demo of the Clinical Trial Landscape Agent.

Shows results the pipeline already produced (results/<disease>/): no API key,
no LLM calls, nothing is searched or generated here.
Run: uv run streamlit run demo/app.py
"""

import json
import re
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
REPO = "https://github.com/MariaGalanty/clinical-trial-landscape-agent"

PHASES = ["Early phase 1", "Phase 1", "Phase 1/2", "Phase 2", "Phase 2/3", "Phase 3", "Phase 4", "No phase"]
# One colour per meaning, the same in every chart (and as in the analysis notebook)
STATUS = {
    "found": ("Outcome found", "#257de0"),
    "ongoing": ("Ongoing, no news", "#f47230"),
    "not_found": ("Not found", "#c4c4c4"),
    "invalid_citation": ("Invalid citation", "#ec4647"),
}
OUTCOME = {
    "positive": ("Positive", "#2370cd"),
    "mixed": ("Mixed", "#a6a6a6"),
    "negative": ("Negative", "#ec4647"),
    "no_efficacy_data": ("No efficacy data", "#dedede"),
}

st.set_page_config(page_title="Clinical Trial Landscape Agent", page_icon="🧪", layout="wide")


# ---------- Data ----------


@st.cache_data
def load(disease: str):
    folder = RESULTS / disease
    table = pd.read_csv(folder / "landscape.csv")
    table["phase"] = table["phase"].fillna("No phase")
    with open(folder / "trials.jsonl", encoding="utf-8") as f:
        trials = {t["nct_id"]: t for t in map(json.loads, f)}
    meta = json.loads((folder / "run_meta.json").read_text(encoding="utf-8"))
    summary = folder / "run_summary.md"
    cost = re.search(r"\*\*Total:\*\* \$([\d.]+)", summary.read_text(encoding="utf-8")) if summary.exists() else None
    qa_path = folder / "qa_examples.jsonl"
    qa = []
    if qa_path.exists():
        with qa_path.open(encoding="utf-8") as f:
            qa = [json.loads(line) for line in f]
    return table, trials, meta, (float(cost.group(1)) if cost else None), qa


def pretty(disease: str) -> str:
    return disease.replace("_", " ").capitalize()


def md(text: str) -> str:
    """Escape $ so Streamlit does not read it as LaTeX math."""
    return text.replace("$", "\\$")


def source_link(source: dict, nct_id: str) -> str:
    """Markdown link to where a claim's source can be checked."""
    ref = source["reference"]
    if source["kind"] == "pubmed":
        return f"[PubMed {ref}](https://pubmed.ncbi.nlm.nih.gov/{ref}/)"
    if source["kind"] == "web":
        domain = re.sub(r"^https?://(www\.)?", "", ref).split("/")[0]
        return f"[{domain}]({ref})"
    tab = "?tab=results" if ref == "registry:results" else ""
    return f"[{ref}](https://clinicaltrials.gov/study/{nct_id}{tab})"


def stacked_by_phase(table: pd.DataFrame, column: str, palette: dict) -> alt.Chart:
    """Trials per phase, split by `column`. Fixed colours and order, hover for numbers."""
    data = table[table[column].isin(palette)]
    counts = data.groupby(["phase", column]).size().reset_index(name="trials")
    counts["label"] = counts[column].map(lambda k: palette[k][0])
    counts["order"] = counts[column].map({k: i for i, k in enumerate(palette)})
    present = [k for k in palette if k in set(counts[column])]
    return (
        alt.Chart(counts)
        .mark_bar(stroke="white", strokeWidth=1.5)
        .encode(
            y=alt.Y("phase:N", sort=[p for p in PHASES if p in set(counts["phase"])], title=None,
                    axis=alt.Axis(labelOverlap=False)),
            x=alt.X("trials:Q", title="Trials"),
            color=alt.Color(
                "label:N",
                scale=alt.Scale(domain=[palette[k][0] for k in present], range=[palette[k][1] for k in present]),
                legend=alt.Legend(orient="top", title=None),
            ),
            order=alt.Order("order:Q"),
            tooltip=[alt.Tooltip("phase:N", title="Phase"), alt.Tooltip("label:N", title="Group"), "trials:Q"],
        )
        .properties(height=36 * counts["phase"].nunique())
    )


# ---------- Sidebar ----------

diseases = sorted(p.name for p in RESULTS.iterdir() if (p / "landscape.csv").exists())
disease = st.sidebar.selectbox(
    "Disease", diseases, format_func=pretty,
    index=diseases.index("amyotrophic_lateral_sclerosis") if "amyotrophic_lateral_sclerosis" in diseases else 0,
)
table, trials, meta, run_cost, qa_examples = load(disease)

st.sidebar.markdown(
    f"**Run:** `{meta['run_id']}`  \n**Model:** `{meta['model']}`  \n"
    f"**Trials:** {len(table)} drug trials"
    + (f"  \n**Pipeline cost:** \\${run_cost:.2f}" if run_cost else "")
)
st.sidebar.markdown(f"[Code on GitHub]({REPO})")
st.sidebar.divider()
st.sidebar.markdown(
    "**Project status: in progress**  \n"
    "Done: trial pipeline with citation checks, outcome labels, Q&A agent, ALS and SMA runs.  \n"
    "Next: evaluation of the Q&A agent and a hand-checked sample of outcome labels."
)

# ---------- Header ----------

st.title("Clinical Trial Landscape Agent")
st.markdown(
    "What happened to **every drug trial** for a disease: results, why trials stopped, "
    "and the progress of ongoing ones. **Every claim cites a source** that was fetched in "
    "the run, and an honest *not found* beats a wrong answer."
)
st.info(
    "**Static demo: no API key is connected.** Everything here was produced earlier by the "
    "pipeline and the Q&A agent; nothing is searched or generated on this page. "
    "Outcome labels are made by an LLM and are not yet hand-checked.",
    icon="ℹ️",
)

how, landscape, explore, qa_tab = st.tabs(["How it works", "Landscape summary", "Explore trials", "Q&A agent"])

# ---------- How it works ----------

with how:
    diagram, text = st.columns([3, 2], gap="large")
    with diagram:
        st.graphviz_chart(
            """
            digraph {
              rankdir=TB; bgcolor="transparent"; nodesep=0.3; ranksep=0.3;
              node [shape=box, style="rounded,filled", fillcolor="#f5f7fa", color="#c2c2c2",
                    fontname="Helvetica", fontsize=14, margin="0.15,0.06"];
              edge [color="#8a8a8a", fontname="Helvetica", fontsize=12, fontcolor="#555555"];

              registry   [label="ClinicalTrials.gov\\nall drug trials for one disease"];
              summariser [label="Summariser (LLM)\\nregistry record, posted results,\\nPubMed abstracts"];
              check      [label="Citation check (code)\\nclaims citing sources not fetched\\nin this run are dropped",
                          fillcolor="#e3eefc", color="#257de0"];
              agent      [label="Web agent (LangGraph)\\nweb search; the model picks\\nup to 5 pages to read"];
              label      [label="Outcome label (LLM)\\npositive / negative / mixed /\\nno efficacy data"];
              results    [label="Results per disease\\ncited claims, landscape table,\\nreport, notebook"];
              qa         [label="Q&A agent (LangGraph)\\nread-only SQL + trial lookup,\\nrefs checked in code"];

              registry -> summariser -> check;
              check -> agent [label=" not found\\n or ongoing"];
              agent -> check [label=" new claims"];
              check -> label [label=" outcome found"];
              check -> results [label=" still not found:\\n said honestly"];
              label -> results -> qa;
            }
            """,
            width="stretch",
        )
    with text:
        st.markdown("##### Cheapest source first")
        st.markdown(
            "The registry record, results posted on ClinicalTrials.gov and PubMed abstracts are "
            "read first, in one LLM call. The web agent only runs for trials whose outcome is "
            "still unknown, and code limits it to the pages its search returned."
        )
        st.markdown("##### Guardrails in code, not only in prompts")
        st.markdown(
            "- Every claim must cite a source fetched in this run, or it is dropped\n"
            "- Registry fields that only restate the record do not count as evidence\n"
            "- Q&A: one read-only `SELECT`, no file or network access, max 6 tool calls\n"
            "- Q&A answers may only cite refs the agent was shown"
        )
        st.markdown("##### Traceable and cheap")
        st.markdown(
            "Every LLM call is logged with its tokens, cost and prompt version, and runs are "
            "resumable. One model throughout: `gpt-5.4-mini`. "
            + (f"This disease cost **\\${run_cost:.2f}** for {len(table)} trials." if run_cost else "")
        )
        st.caption(
            "The code is not tied to one disease: the disease is a command-line argument and "
            "its registry data is downloaded automatically. Use the sidebar to switch diseases."
        )

# ---------- Landscape summary ----------

with landscape:
    n = len(table)
    found = int((table["status"] == "found").sum())
    by_web = int((table["answered_by"] == "web agent").sum())
    searched = int(table["answered_by"].eq("web agent").sum() + table["status"].isin(["not_found", "ongoing"]).sum())
    efficacy = table[table["primary_endpoint_kind"] == "efficacy"]
    met = int((efficacy["primary_endpoint_met"] == "yes").sum())

    cols = st.columns(4)
    cols[0].metric("Drug trials", n)
    cols[1].metric("Outcome found", f"{found} ({found / n:.0%})")
    cols[2].metric("Found by the web agent", by_web)
    cols[3].metric("Efficacy primary endpoint met", f"{met} of {len(efficacy)}")

    left, right = st.columns(2)
    with left:
        st.markdown("##### Was the outcome found?")
        st.altair_chart(stacked_by_phase(table, "status", STATUS), width="stretch")
    with right:
        st.markdown("##### Outcome of trials with a found outcome")
        st.altair_chart(stacked_by_phase(table, "outcome", OUTCOME), width="stretch")
    st.caption(
        "No efficacy data = the primary endpoint measured safety, pharmacokinetics or similar, "
        "or the trial stopped before efficacy was measured."
    )

    st.markdown("##### Key findings")
    outcomes = efficacy["outcome"].value_counts()
    stopped = table[table["registry_status"].isin(["TERMINATED", "WITHDRAWN", "SUSPENDED"])]
    reasons = stopped["stop_category"].fillna("not reported").value_counts()
    findings = [
        f"The pipeline found the outcome of **{found} of {n} trials ({found / n:.0%})**; "
        f"the web agent added **{by_web}** of them"
        + (f" ({by_web / searched:.0%} of the {searched} trials it searched)." if searched else "."),
        f"Of the **{len(efficacy)}** labelled trials with an **efficacy** primary endpoint, "
        f"**{met}** met it: {outcomes.get('positive', 0)} positive, {outcomes.get('mixed', 0)} mixed, "
        f"{outcomes.get('negative', 0)} negative.",
    ]
    if len(stopped):
        top = ", ".join(f"{k.replace('_', ' ')} ({v})" for k, v in reasons.head(3).items())
        findings.append(f"**{len(stopped)}** trials were stopped early; most common reasons: {top}.")
    findings.append(
        f"**{int((table['status'] == 'not_found').sum())}** trials have no reported outcome anywhere "
        "the pipeline looked. They are marked *not found* rather than guessed."
    )
    st.markdown("\n".join(f"- {f}" for f in findings))
    st.markdown(f"Full report with every claim and source: [landscape.md]({REPO}/blob/main/results/{disease}/landscape.md)")

# ---------- Explore trials ----------

with explore:
    c1, c2, c3, c4 = st.columns(4)
    phases = c1.multiselect("Phase", [p for p in PHASES if p in set(table["phase"])])
    statuses = c2.multiselect("Outcome found?", [k for k in STATUS if k in set(table["status"])],
                              format_func=lambda k: STATUS[k][0])
    outcomes_f = c3.multiselect("Outcome", list(OUTCOME), format_func=lambda k: OUTCOME[k][0])
    drug = c4.text_input("Drug name contains")

    shown = table
    if phases:
        shown = shown[shown["phase"].isin(phases)]
    if statuses:
        shown = shown[shown["status"].isin(statuses)]
    if outcomes_f:
        shown = shown[shown["outcome"].isin(outcomes_f)]
    if drug:
        shown = shown[shown["drugs"].str.contains(drug, case=False, na=False, regex=False)]

    st.caption(f"{len(shown)} trials. Pick one below to see its claims and sources.")
    st.dataframe(
        shown[["nct_id", "brief_title", "drugs", "phase", "registry_status",
               "status", "outcome", "primary_endpoint_met"]],
        hide_index=True, width="stretch", height=300,
    )

    if len(shown):
        nct_id = st.selectbox(
            "Trial", shown["nct_id"],
            format_func=lambda x: f"{x} | {trials[x]['brief_title'][:100]}",
        )
        t = trials[nct_id]
        row = table.set_index("nct_id").loc[nct_id]
        st.markdown(f"#### {md(t['brief_title'])}")
        st.markdown(
            f"[{nct_id} on ClinicalTrials.gov](https://clinicaltrials.gov/study/{nct_id}) · "
            f"{row['phase']} · {t['overall_status']} · drugs: {md(', '.join(t['interventions']))}"
        )
        st.markdown(f"**Primary endpoint (registry):** {md(t.get('primary_endpoint') or 'not given')}")
        if pd.notna(row["outcome"]):
            st.markdown(
                f"**Outcome label:** {OUTCOME[row['outcome']][0]} "
                f"(primary endpoint met: {row['primary_endpoint_met']}). {md(str(row['outcome_reason']))}"
            )
        st.markdown(f"**Claims** ({STATUS.get(t['status'], (t['status'],))[0].lower()})")
        if not t["claims"]:
            st.write("No claims: no source the pipeline read reported the outcome.")
        for claim in t["claims"]:
            links = ", ".join(source_link(s, nct_id) for s in claim["sources"])
            st.markdown(f"- {md(claim['text'])}  \n  <small>{claim['topic']} · {links}</small>",
                        unsafe_allow_html=True)
        if t.get("search_note"):
            st.caption(f"Web agent's note: {t['search_note']}")

# ---------- Q&A agent ----------

with qa_tab:
    st.markdown(
        "The Q&A agent answers questions about this disease's results. It writes **read-only SQL** "
        "over two tables (trials and claims) and can look up single trials. Every statement must "
        "cite what the agent was shown: a query result (`sql:1`), a claim (`NCT…#1`) or a trial. "
        "Code drops statements that cite anything else."
    )
    if not qa_examples:
        st.warning("No pre-computed answers for this disease yet.")
    claims_by_id = {
        f"{nct}#{i}": (nct, c) for nct, t in trials.items() for i, c in enumerate(t["claims"], 1)
    }

    def ref_md(ref: str) -> str:
        if ref.startswith("sql:"):
            return f"`{ref}`"
        if ref in claims_by_id:
            nct, claim = claims_by_id[ref]
            return f"`{ref}` " + ", ".join(source_link(s, nct) for s in claim["sources"])
        return f"[{ref}](https://clinicaltrials.gov/study/{ref})"

    for ex in qa_examples:
        with st.expander(ex["question"], expanded=False):
            if ex["statements"]:
                for s in ex["statements"]:
                    refs = " · ".join(ref_md(r) for r in s["refs"])
                    st.markdown(f"- {md(s['text'])}  \n  <small>{refs}</small>", unsafe_allow_html=True)
            if ex.get("not_answerable_reason"):
                box = st.info if ex["statements"] else st.warning
                label = "Not covered by the data" if ex["statements"] else "Not answerable from this data"
                box(f"**{label}:** {md(ex['not_answerable_reason'])}")
            for i, q in enumerate(ex["queries"], 1):
                st.code(f"-- sql:{i}\n{q.strip()}", language="sql")
            if ex["dropped"]:
                st.markdown("**Removed by the ref check** (cited something the agent was not shown):")
                for d in ex["dropped"]:
                    st.markdown(f"- ~~{md(d)}~~")
            st.caption(
                f"{ex['n_tool_calls']} tool calls · \\${ex['cost_usd']:.4f} · {ex['handler']}"
            )
