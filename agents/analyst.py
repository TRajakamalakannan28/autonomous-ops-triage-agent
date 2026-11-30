import os
import sys
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition

# Root folder path-a add panrom so tools import aagum
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from tools.db_tools import run_readonly_sql

load_dotenv()

# 1. Namma SQL function-a LangChain Tool-a maathurom
@tool
def query_orders_db(sql_query: str) -> str:
    """Runs a read-only SQLite SELECT query on the 'orders' table.
    Table schema: orders(order_id, region, payment_gateway, status, amount, error_code)
    """
    return run_readonly_sql(sql_query)

tools = [query_orders_db]

# 2. Gemini LLM-oda indha tool-a bind panrom
llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0)
llm_with_tools = llm.bind_tools(tools)

SYSTEM_PROMPT = """You are a Senior Data & Operations Analyst Agent.
Your job is to investigate operational issues by querying the SQLite 'orders' table.
Table schema: orders(order_id, region, payment_gateway, status, amount, error_code).
Always run SQL queries to verify facts before answering. Summarize the root cause clearly."""

# 3. Agent Node (Yosichu decision edukkum)
def analyst_node(state: MessagesState):
    messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    response = llm_with_tools.invoke(messages)
    return {"messages": [response]}

# 4. LangGraph Workflow Build Panrom
builder = StateGraph(MessagesState)
builder.add_node("analyst", analyst_node)
builder.add_node("tools", ToolNode(tools))

builder.add_edge(START, "analyst")
builder.add_conditional_edges("analyst", tools_condition)  # Tool venumna 'tools'-ku pogum, illana END
builder.add_edge("tools", "analyst")  # Tool result vandhadhum thirumba analyst-ku pogum

analyst_graph = builder.compile()

# Test Run
if __name__ == "__main__":
    user_query = "Check our orders data and tell me if there are any failures, which region/gateway is affected, and the exact error code."
    print("Agent investigating...\n")
    result = analyst_graph.invoke({"messages": [HumanMessage(content=user_query)]})
    print("--- FINAL DIAGNOSIS ---")
    print(result["messages"][-1].content)