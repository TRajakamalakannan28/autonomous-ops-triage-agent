import os
import requests
import pandas as pd
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

st.set_page_config(page_title="Enterprise Ops Triage Platform", page_icon="🛡️", layout="wide")

st.title("🛡️ Autonomous Data & Ops Triage Platform")
st.caption("100K Scale Telemetry • sqlglot AST Security • PII Masking • FastAPI + LangGraph HITL")

# Fetch live telemetry from FastAPI backend
try:
    telemetry = requests.get(f"{API_BASE_URL}/api/v1/telemetry", timeout=5).json()
except Exception:
    st.error("⚠️ FastAPI Backend is offline! Start it with: `uvicorn api:app --reload`")
    st.stop()

kpis = telemetry["kpis"]
total_orders = kpis["total_orders"]
failed_orders = kpis["failed_orders"]
failure_rate = round((failed_orders / total_orders) * 100, 2) if total_orders else 0

# KPI Row
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Orders (6h Window)", f"{total_orders:,}")
c2.metric("Failed Orders", f"{failed_orders:,}", delta=f"{failure_rate}% fail rate", delta_color="inverse")
c3.metric("Revenue at Risk", f"₹{kpis['revenue_at_risk']:,.2f}")
c4.metric("Security Layer", "AST SQL + PII Masking")

st.divider()

left_col, right_col = st.columns([1.15, 1.15])

with left_col:
    st.subheader("🔀 Live Gateway Routing Config (`gateway_routing_rules`)")
    routing_df = pd.DataFrame(telemetry["routing_rules"])
    st.dataframe(routing_df, use_container_width=True, hide_index=True)

    st.subheader("📊 Gateway Health across 1,00,000 Orders")
    bk_df = pd.DataFrame(telemetry["breakdown"])
    pivot_df = bk_df.pivot(index=["region", "payment_gateway"], columns="status", values="count").fillna(0).astype(int).reset_index()
    st.dataframe(pivot_df, use_container_width=True, hide_index=True)

    st.subheader("🚨 Error Breakdown")
    err_df = pd.DataFrame(telemetry["errors"])
    st.dataframe(err_df, use_container_width=True, hide_index=True)

with right_col:
    st.subheader("🤖 FastAPI Multi-Agent Triage & HITL Console")

    if "triage_data" not in st.session_state:
        st.session_state.triage_data = None
    if "exec_result" not in st.session_state:
        st.session_state.exec_result = None

    b1, b2 = st.columns(2)
    with b1:
        if st.button("🔍 Trigger Autonomous Triage", type="primary", use_container_width=True):
            st.session_state.exec_result = None
            with st.spinner("Calling FastAPI -> Analyst (AST SQL + PII Mask) -> Planner -> Critic..."):
                res = requests.post(f"{API_BASE_URL}/api/v1/triage", json={}, timeout=120)
                if res.status_code == 200:
                    st.session_state.triage_data = res.json()
                    st.rerun()
                else:
                    st.error(f"API Error: {res.text}")

    with b2:
        if st.button("🔄 Clear Console", use_container_width=True):
            st.session_state.triage_data = None
            st.session_state.exec_result = None
            st.rerun()

    if st.session_state.triage_data:
        data = st.session_state.triage_data
        plan = data["plan"]
        metrics = data["metrics"]

        st.success(f"✅ Critic Guardrail Verified (Thread ID: `{data['thread_id']}`)")

        st.markdown("### 📋 Verified Remediation Plan")
        st.info(
            f"**Affected Region:** `{plan['region']}`  \n"
            f"**Failing Gateway:** `{plan['failed_gateway']}` (`{plan['error_code']}`)  \n"
            f"**Backup Gateway:** `{plan['backup_gateway']}`  \n"
            f"**Root Cause Reasoning:** {plan['reasoning']}"
        )

        m1, m2, m3 = st.columns(3)
        m1.metric("Triage Latency", f"{metrics['latency_sec']}s")
        m2.metric("LLM Calls", metrics["llm_calls"])
        m3.metric("Tokens Used", metrics["tokens_used"])

        if not st.session_state.exec_result:
            st.warning("⏸️ **HITL CHECKPOINT ACTIVE:** Approve to update live `gateway_routing_rules` table in DB.")
            a1, a2 = st.columns(2)
            with a1:
                if st.button("✅ Approve & Update Live Routing", type="primary", use_container_width=True):
                    ap_res = requests.post(
                        f"{API_BASE_URL}/api/v1/approve/{data['thread_id']}",
                        json={"approved": True, "operator_id": "KAMALA_KANNAN_NOC"},
                        timeout=30
                    ).json()
                    st.session_state.exec_result = ap_res
                    st.rerun()
            with a2:
                if st.button("❌ Reject Action", use_container_width=True):
                    ap_res = requests.post(
                        f"{API_BASE_URL}/api/v1/approve/{data['thread_id']}",
                        json={"approved": False, "operator_id": "KAMALA_KANNAN_NOC"},
                        timeout=30
                    ).json()
                    st.session_state.exec_result = ap_res
                    st.rerun()

        if st.session_state.exec_result:
            res_obj = st.session_state.exec_result
            if res_obj["status"] == "EXECUTED":
                st.success(f"🚀 {res_obj['message']}")
            else:
                st.error(f"🛑 {res_obj['message']}")
    else:
        st.info("Click **Trigger Autonomous Triage** to investigate 1,00,000 orders via FastAPI backend.")