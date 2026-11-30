# 🛡️ Autonomous Data & Ops Triage Platform (Multi-Agent HITL System)

An enterprise-grade, stateful **Multi-Agent AI Operations Engine** built with **LangGraph, FastAPI, Pydantic, and SQLite**. It autonomously investigates payment gateway outages across **1,00,000+ transactions**, validates remediation plans via a deterministic **Critic Guardrail**, masks customer PII, and pauses at a persistent **Human-in-the-Loop (HITL)** checkpoint before mutating live routing rules.

![Dashboard Preview](docs/dashboard.png)

## 🏗️ System Architecture

```text
[Streamlit NOC UI] ──(REST API)──▶ [FastAPI Backend (/triage, /approve)]
                                          │
                                          ▼
                            [LangGraph State Machine]
                                          │
          ┌───────────────────────────────┴───────────────────────────────┐
          ▼                                                               ▼
  [1. Analyst Agent] ──(sqlglot AST + PII Masking)──▶ [Read-Only SQLite DB (100K Rows)]
          │
          ▼
  [2. Structured Planner] ──(Pydantic Schema)──▶ [3. Critic Verifier] ──(Self-Correction Loop)
                                                          │
                                                (Verified & Paused)
                                                          ▼
                                            [4. HITL Checkpoint (SQLite)]
                                                          │
                                              (Operator Approval via API)
                                                          ▼
                                            [5. Action Executor] ──▶ Updates Live Routing Table