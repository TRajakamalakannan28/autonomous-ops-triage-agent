import re
import sqlite3
import pandas as pd
import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"orders", "gateway_routing_rules"}

def mask_pii_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Masks sensitive customer PII columns and regex patterns before data reaches the LLM."""
    df = df.copy()
    for col in df.columns:
        col_lower = col.lower()
        if "email" in col_lower:
            df[col] = df[col].apply(
                lambda x: re.sub(r"(^[^@]{2})[^@]*(@.*$)", r"\1***\2", str(x)) if pd.notnull(x) else x
            )
        elif "phone" in col_lower or "mobile" in col_lower:
            df[col] = df[col].apply(
                lambda x: re.sub(r"\d(?=\d{4})", "X", str(x)) if pd.notnull(x) else x
            )
    return df

def validate_and_harden_sql(sql_query: str) -> str:
    """Uses AST parsing (sqlglot) to block mutations, unauthorized tables, and unbounded scans."""
    try:
        statements = sqlglot.parse(sql_query, read="sqlite")
    except Exception as e:
        raise ValueError(f"SQL Syntax Error: {e}")

    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Security Block: Exactly one SQL statement is allowed.")

    ast = statements[0]

    # 1. Must strictly be a SELECT statement
    if not isinstance(ast, exp.Select):
        raise ValueError(f"Security Block: Only SELECT queries are allowed. Detected: {type(ast).__name__}")

    # 2. Block any write/DDL sub-expressions anywhere in the AST
    forbidden_nodes = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Create, exp.Command)
    if ast.find(*forbidden_nodes):
        raise ValueError("Security Block: Write/DDL operations are strictly prohibited.")

    # 3. Verify only whitelisted tables are accessed
    for table in ast.find_all(exp.Table):
        if table.name.lower() not in ALLOWED_TABLES:
            raise ValueError(f"Security Block: Access to table '{table.name}' is denied.")

    # 4. Enforce LIMIT on non-aggregated queries so 1,00,000 rows don't overflow LLM context
    has_aggregation = bool(ast.find(exp.AggFunc)) or bool(ast.find(exp.Group))
    if not has_aggregation and not ast.args.get("limit"):
        ast = ast.limit(50)

    return ast.sql(dialect="sqlite")

def run_readonly_sql(sql_query: str) -> str:
    try:
        safe_sql = validate_and_harden_sql(sql_query)
    except ValueError as ve:
        return str(ve)

    try:
        # Open SQLite in true OS-level Read-Only URI mode
        conn = sqlite3.connect("file:data/company_ops.db?mode=ro", uri=True)
        df = pd.read_sql_query(safe_sql, conn)
        conn.close()

        if df.empty:
            return "Query executed successfully, returned 0 rows."

        # Apply PII Masking Middleware before returning to Agent
        masked_df = mask_pii_dataframe(df)
        return masked_df.to_markdown(index=False)
    except Exception as e:
        return f"Database Execution Error: {str(e)}"