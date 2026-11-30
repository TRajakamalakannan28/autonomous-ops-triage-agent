import time
import sqlite3
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from main_graph import graph

app = FastAPI(
    title="Autonomous Ops Triage Engine API",
    description="Enterprise Multi-Agent Incident Triage with HITL Checkpointing & Guardrails",
    version="1.0.0"
)

class TriageRequest(BaseModel):
    prompt: str = "Investigate order failures across regions and prepare a safe traffic reroute plan."

class ApprovalRequest(BaseModel):
    approved: bool
    operator_id: str = "NOC_ENGINEER_01"

@app.get("/api/v1/telemetry")
def get_telemetry():
    conn = sqlite3.connect("file:data/company_ops.db?mode=ro", uri=True)
    
    kpi_df = pd.read_sql_query("""
        SELECT 
            COUNT(*) as total_orders,
            SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed_orders,
            ROUND(SUM(CASE WHEN status = 'FAILED' THEN amount ELSE 0 END), 2) as revenue_at_risk
        FROM orders
    """, conn)

    breakdown_df = pd.read_sql_query("""
        SELECT region, payment_gateway, status, COUNT(*) as count
        FROM orders
        GROUP BY region, payment_gateway, status
    """, conn)

    errors_df = pd.read_sql_query("""
        SELECT region, payment_gateway, error_code, COUNT(*) as failed_count, ROUND(SUM(amount), 2) as loss_inr
        FROM orders
        WHERE status = 'FAILED'
        GROUP BY region, payment_gateway, error_code
        ORDER BY failed_count DESC
    """, conn)

    routing_df = pd.read_sql_query("SELECT * FROM gateway_routing_rules", conn)
    conn.close()

    return {
        "kpis": kpi_df.to_dict(orient="records")[0],
        "breakdown": breakdown_df.to_dict(orient="records"),
        "errors": errors_df.to_dict(orient="records"),
        "routing_rules": routing_df.to_dict(orient="records")
    }

@app.post("/api/v1/triage")
def start_triage(req: TriageRequest):
    thread_id = f"inc_{int(time.time())}"
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 12}

    start_t = time.time()
    try:
        for _ in graph.stream(
            {"messages": [HumanMessage(content=req.prompt)], "llm_calls": 0, "total_tokens": 0},
            config,
            stream_mode="values"
        ):
            pass
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent execution error: {str(e)}")

    latency = round(time.time() - start_t, 2)
    state = graph.get_state(config)
    if not state or not state.values.get("plan"):
        raise HTTPException(status_code=500, detail="Agent failed to produce a verified remediation plan.")

    return {
        "thread_id": thread_id,
        "status": "PAUSED_FOR_HITL",
        "next_node": list(state.next),
        "plan": state.values["plan"],
        "metrics": {
            "latency_sec": latency,
            "llm_calls": state.values.get("llm_calls", 0),
            "tokens_used": state.values.get("total_tokens", 0)
        }
    }

@app.post("/api/v1/approve/{thread_id}")
def approve_or_reject(thread_id: str, req: ApprovalRequest):
    config = {"configurable": {"thread_id": thread_id}}
    state = graph.get_state(config)

    if not state or not state.values:
        raise HTTPException(status_code=404, detail="Incident thread_id not found in checkpoint DB.")

    if not req.approved:
        return {
            "thread_id": thread_id,
            "status": "REJECTED",
            "message": f"Action REJECTED by {req.operator_id}. Live gateway routing unchanged."
        }

    for _ in graph.stream(None, config, stream_mode="values"):
        pass

    final_msg = graph.get_state(config).values["messages"][-1].content
    return {
        "thread_id": thread_id,
        "status": "EXECUTED",
        "message": final_msg
    }