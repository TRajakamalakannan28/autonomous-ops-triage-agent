import os
import time
import sqlite3
from typing import TypedDict, Annotated, Optional
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage, BaseMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.sqlite import SqliteSaver

from tools.db_tools import run_readonly_sql
from tools.action_tools import switch_payment_gateway
from agents.schemas import RemediationPlan

load_dotenv()

class OpsState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    plan: Optional[dict]
    critic_approved: bool
    llm_calls: int
    total_tokens: int

@tool
def query_orders_db(sql_query: str) -> str:
    """Runs a read-only SQLite SELECT query on 'orders(order_id, timestamp, region, payment_gateway, status, amount, error_code, customer_email, customer_phone)'."""
    return run_readonly_sql(sql_query)

# Fast failover: max_retries=0 + timeout=20 so 429 switches immediately without hanging
primary_llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash", temperature=0, max_retries=0, timeout=20)
fallback_llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", temperature=0, max_retries=1, timeout=20)

analyst_llm = primary_llm.bind_tools([query_orders_db]).with_fallbacks(
    [fallback_llm.bind_tools([query_orders_db])]
)
planner_llm = primary_llm.with_structured_output(RemediationPlan).with_fallbacks(
    [fallback_llm.with_structured_output(RemediationPlan)]
)

def extract_tokens(response) -> int:
    usage = getattr(response, "usage_metadata", None)
    if usage and isinstance(usage, dict):
        return usage.get("total_tokens", 0)
    return 0

def analyst_node(state: OpsState):
    sys_msg = SystemMessage(content=(
        "You are an Ops Triage Analyst. Run ONE SQL query grouping 'orders' by 'region', 'payment_gateway', 'status', and 'error_code' "
        "with COUNT(*) to identify the exact affected region, failing gateway, exact error_code, and which backup gateway is succeeding in that region."
    ))
    response = analyst_llm.invoke([sys_msg] + state["messages"])
    tokens = extract_tokens(response)
    return {
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1,
        "total_tokens": state.get("total_tokens", 0) + tokens
    }

def route_analyst(state: OpsState):
    last_msg = state["messages"][-1]
    if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
        return "tools"
    return "planner"

def planner_node(state: OpsState):
    prompt = [
        *state["messages"],
        HumanMessage(content="Based on the investigation above, extract the structured RemediationPlan now. Ensure exact error_code is included.")
    ]
    structured_plan: RemediationPlan = planner_llm.invoke(prompt)
    return {
        "plan": structured_plan.model_dump(),
        "llm_calls": state.get("llm_calls", 0) + 1
    }

def critic_node(state: OpsState):
    plan = state["plan"]
    region = plan["region"]
    backup = plan["backup_gateway"]
    failed = plan["failed_gateway"]
    error_code = plan["error_code"]

    if not error_code or error_code.lower() in ["unknown", "none", "n/a"]:
        feedback = "CRITIC REJECTED: error_code is missing. Query 'error_code' column for failed orders."
        return {"critic_approved": False, "messages": [HumanMessage(content=feedback)]}

    if backup.lower() == failed.lower():
        feedback = f"CRITIC REJECTED: Cannot use failing gateway '{backup}' as backup."
        return {"critic_approved": False, "messages": [HumanMessage(content=feedback)]}

    conn = sqlite3.connect("file:data/company_ops.db?mode=ro", uri=True)
    cursor = conn.cursor()

    cursor.execute(
        "SELECT COUNT(*) FROM orders WHERE region = ? AND payment_gateway = ? AND status = 'FAILED' AND error_code = ?",
        (region, failed, error_code)
    )
    fail_count = cursor.fetchone()[0]

    if fail_count == 0:
        conn.close()
        feedback = f"CRITIC REJECTED: 0 failures found for '{failed}' in '{region}' with error '{error_code}'."
        return {"critic_approved": False, "messages": [HumanMessage(content=feedback)]}

    cursor.execute(
        "SELECT COUNT(*) FROM orders WHERE region = ? AND payment_gateway = ? AND status = 'SUCCESS'",
        (region, backup)
    )
    ok_count = cursor.fetchone()[0]
    conn.close()

    if ok_count == 0:
        feedback = f"CRITIC REJECTED: Backup gateway '{backup}' has 0 verified SUCCESS transactions in '{region}'."
        return {"critic_approved": False, "messages": [HumanMessage(content=feedback)]}

    print(f"\n[CRITIC VERIFIED] Region '{region}' ({fail_count} fails with {error_code}) & backup '{backup}' ({ok_count} ok) confirmed.")
    return {"critic_approved": True}

def route_critic(state: OpsState):
    return "action_executor" if state["critic_approved"] else "analyst"

def action_executor_node(state: OpsState):
    plan = state["plan"]
    result = switch_payment_gateway(
        region=plan["region"],
        failed_gateway=plan["failed_gateway"],
        backup_gateway=plan["backup_gateway"]
    )
    return {"messages": [HumanMessage(content=result)]}

builder = StateGraph(OpsState)
builder.add_node("analyst", analyst_node)
builder.add_node("tools", ToolNode([query_orders_db]))
builder.add_node("planner", planner_node)
builder.add_node("critic", critic_node)
builder.add_node("action_executor", action_executor_node)

builder.add_edge(START, "analyst")
builder.add_conditional_edges("analyst", route_analyst, {"tools": "tools", "planner": "planner"})
builder.add_edge("tools", "analyst")
builder.add_edge("planner", "critic")
builder.add_conditional_edges("critic", route_critic, {"action_executor": "action_executor", "analyst": "analyst"})
builder.add_edge("action_executor", END)

checkpoint_conn = sqlite3.connect("data/checkpoints.db", check_same_thread=False)
memory = SqliteSaver(checkpoint_conn)

graph = builder.compile(
    checkpointer=memory,
    interrupt_before=["action_executor"]
)