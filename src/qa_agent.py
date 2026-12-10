"""Q&A agent (LangGraph): answers questions about one disease's results, with citations.

The model writes SQL and asks for trials; code runs the tools (src/qa_tools.py),
numbers the query results, records every ref it showed the model, and at the end
drops answer statements that cite anything else. Same idea as the citation check.
"""

import json
import re
import sys
from datetime import datetime
from functools import cache
from typing import Annotated, TypedDict

from dotenv import find_dotenv, load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

from llm_log import LOG_PATH, logged_call
from qa_data import connect, schema_text
from qa_tools import get_trial, run_sql
from schemas import QAAnswer, Statement

load_dotenv(find_dotenv())

MODEL = "gpt-5.4-mini"
REASONING_EFFORT = "low"
HANDLER = f"qa_agent_v3_{MODEL}_{REASONING_EFFORT}"  # v3: answer rules in schema + final message; labelled get_trial
MAX_TOOL_CALLS = 6

CLAIM_ID = re.compile(r"NCT\d{8}#\d+")  # e.g. NCT00047723#1

INSTRUCTIONS = """You answer questions about the drug trials of one disease, using ONLY the
data in two SQL tables (DuckDB). You cannot see the data: use the tools.

Tools:
- RunSQL: one read-only SELECT. Use it to count, filter and list trials and to read claims.
  Each result starts with its id, e.g. [sql:1].
- GetTrial: one trial's registry facts, outcome label and claims (with claim ids).

About the data:
- status = did this project (other agent) find the trial's outcome (found / ongoing / not_found).
  registry_status = the trial's status in ClinicalTrials.gov. Do not mix them up.
- outcome, primary_endpoint_kind and primary_endpoint_met are set only for trials with
  status = 'found'. NULL means the outcome is unknown, NOT negative.
- Outcome labels were made by an LLM from the claims; claims are the evidence.
- drugs holds the names listed in the registry, joined with '; '. Search with ILIKE '%name%'.
  A drug may be listed under a code name, so a name search can miss trials: say so.
- If a result says "showing the first 50", it is not complete: count with COUNT/GROUP BY.If you need the rows themselves, page with ORDER BY ... LIMIT 50 OFFSET 50 (each page
  is one tool call), or say that the list is cut.

How to answer:
- Use only tool results. No outside knowledge about drugs, sponsors or the disease.
- Every statement cites the refs it is based on, copied from tool results in this conversation:
  a query id ("sql:2") for numbers and lists, a claim id ("NCT00047723#1") for what a claim
  says, a trial id ("NCT00047723") for registry facts from GetTrial.
- The data covers only this disease's drug trials from one registry snapshot. If the question
  needs anything else (another disease, mechanisms of action, approvals, advice for a person),
  set answerable to false and explain in not_answerable_reason. If the data answers only part
  of the question, answer that part and say in not_answerable_reason what is missing.
- Keep it short: at most 8 statements.
- Do not add explanations or conclusions that no claim states (e.g. why a trial failed,
  unless a claim says why). Keep key qualifiers from the claims, such as the subgroup,
  the time point and whether data are preliminary.

"""

# ------ Tools ------


class RunSQL(BaseModel):
    """Run one read-only SQL SELECT over the tables trials and claims."""

    query: str = Field(description="One DuckDB SELECT statement")


class GetTrial(BaseModel):
    """Get one trial: registry facts, outcome label and its claims with claim ids."""

    nct_id: str = Field(description="e.g. NCT00047723")


llm = ChatOpenAI(
    model=MODEL, reasoning={"effort": REASONING_EFFORT}, use_responses_api=True
)
llm_with_tools = llm.bind_tools([RunSQL, GetTrial], parallel_tool_calls=False)
llm_answer = llm.with_structured_output(
    QAAnswer, method="json_schema", include_raw=True
)


@cache
def get_con(disease: str):
    """One database per disease, built once per Python process."""
    return connect(disease)


class QAState(TypedDict):
    messages: Annotated[list, add_messages]
    disease: str
    run_id: str
    n_calls: int
    queries: list[str]  # successful queries; "sql:n" is queries[n - 1]
    citable: list[
        str
    ]  # every ref shown to the model in this run: the only ones it may cite
    output: QAAnswer | None


def _log(state: QAState, call):
    return logged_call(
        call,
        provider="langchain",
        model=MODEL,
        handler=HANDLER,
        nct_id="qa",
        run_id=state["run_id"],
    )


# ---- Nodes ----


def agent_node(state: QAState) -> dict:
    """The model decides: call a tool, or stop."""
    return {"messages": [_log(state, lambda: llm_with_tools.invoke(state["messages"]))]}


def tools_node(state: QAState) -> dict:
    """Run the requested tools. Number each successful query and record every ref shown."""
    con = get_con(state["disease"])
    queries, citable, new_messages = list(state["queries"]), set(state["citable"]), []
    for call in state["messages"][-1].tool_calls:
        args = call["args"]
        print(
            f"  tool {state['n_calls'] + len(new_messages) + 1}: {call['name']}({args})"
        )
        if call["name"] == "RunSQL":
            text = run_sql(con, args.get("query", ""))
            if not text.startswith(("Query refused", "SQL error")):
                queries.append(args["query"])
                ref = f"sql:{len(queries)}"
                citable.add(ref)
                text = f"[{ref}] {text}"
        elif call["name"] == "GetTrial":
            text = get_trial(con, args.get("nct_id", ""))
            if not text.startswith("No trial"):
                citable.add(args["nct_id"].strip().upper())
        else:
            text = f"Unknown tool: {call['name']}"
        citable |= set(CLAIM_ID.findall(text))  # claims shown, by SQL or by GetTrial
        new_messages.append(ToolMessage(content=text, tool_call_id=call["id"]))
    return {
        "messages": new_messages,
        "queries": queries,
        "citable": sorted(citable),
        "n_calls": state["n_calls"] + len(new_messages),
    }


def answer_node(state: QAState) -> dict:
    """Final answer in the QAAnswer schema."""
    prompt = state["messages"] + [
        HumanMessage(
            "Now give your final answer. Statements: only facts from tool results, "
            "with refs shown above. If you cannot answer, leave statements empty and "
            "explain in not_answerable_reason."
        )
    ]
    result = _log(state, lambda: llm_answer.invoke(prompt))
    return {"output": result["parsed"]}


def route(state: QAState) -> str:
    return "tools" if state["messages"][-1].tool_calls else "answer"


def after_tools(state: QAState) -> str:
    """Limit reached -> answer now, without asking the model for more tools."""
    return "answer" if state["n_calls"] >= MAX_TOOL_CALLS else "agent"


graph = StateGraph(QAState)
graph.add_node("agent", agent_node)
graph.add_node("tools", tools_node)
graph.add_node("answer", answer_node)
graph.add_edge(START, "agent")
graph.add_conditional_edges("agent", route, ["tools", "answer"])
graph.add_conditional_edges("tools", after_tools, ["agent", "answer"])
graph.add_edge("answer", END)
app = graph.compile()


# ---- Citation check + entry point ----


def check_refs(
    statements: list[Statement], citable: set[str]
) -> tuple[list[Statement], list[str]]:
    """Keep statements whose refs were all shown in this run; report the others."""
    kept, dropped = [], []
    for s in statements:
        unknown = [r for r in s.refs if r not in citable]
        if not s.refs or unknown:
            dropped.append(f"{s.text} | bad refs: {unknown or '(no refs)'}")
        else:
            kept.append(s)
    return kept, dropped


def run_cost(run_id: str) -> float:
    with LOG_PATH.open(encoding="utf-8") as f:
        return sum(
            r.get("cost_usd") or 0 for r in map(json.loads, f) if r["run_id"] == run_id
        )


def ask(question: str, disease: str) -> dict:
    """One question -> checked answer, with the queries it ran and its cost."""
    run_id = f"qa-{datetime.now():%Y%m%d-%H%M%S}"
    con = get_con(disease)
    final = app.invoke(
        {
            "messages": [
                SystemMessage(f"{INSTRUCTIONS}\nTables:\n{schema_text(con)}"),
                HumanMessage(question),
            ],
            "disease": disease,
            "run_id": run_id,
            "n_calls": 0,
            "queries": [],
            "citable": [],
            "output": None,
        }
    )
    output = final["output"]
    record = {
        "question": question,
        "disease": disease,
        "run_id": run_id,
        "handler": HANDLER,
        "queries": final["queries"],
        "n_tool_calls": final["n_calls"],
    }
    if output is None:  # refused or cut off
        return record | {
            "answerable": None,
            "statements": [],
            "dropped": [],
            "not_answerable_reason": "The model returned no answer.",
            "cost_usd": run_cost(run_id),
        }
    kept, dropped = check_refs(output.statements, set(final["citable"]))
    return record | {
        "answerable": output.answerable,
        "statements": [s.model_dump() for s in kept],
        "not_answerable_reason": output.not_answerable_reason,
        "dropped": dropped,
        "cost_usd": run_cost(run_id),
    }


if __name__ == "__main__":
    question = (
        " ".join(sys.argv[1:])
        or "How many Phase 3 trials met their primary endpoint? Can you name them and provide their results summary? What year did the trials ended? WHat were the primary endpoints?"
        # or
        # "How many Phase 3 trials missed their primary endpoint?"
        # "Provide a summary of tofersen trials"
    )
    result = ask(question, "amyotrophic_lateral_sclerosis")
    print(f"\nQ: {question}")
    for s in result["statements"]:
        print(f"- {s['text']}  [{', '.join(s['refs'])}]")
    if result["not_answerable_reason"]:
        print(f"Not answerable / missing: {result['not_answerable_reason']}")
    for i, q in enumerate(result["queries"], 1):
        print(f"sql:{i} = {' '.join(q.split())}")
    for d in result["dropped"]:
        print(f"DROPPED: {d}")
    print(f"{result['n_tool_calls']} tool calls, ${result['cost_usd']:.4f}")
