import sqlite3
from datetime import datetime

def switch_payment_gateway(region: str, failed_gateway: str, backup_gateway: str) -> str:
    """Updates live gateway_routing_rules table in DB after HITL approval."""
    conn = sqlite3.connect("data/company_ops.db")
    cursor = conn.cursor()

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute(
        """
        UPDATE gateway_routing_rules
        SET primary_gateway = ?, status = 'REROUTED_SAFE', updated_at = ?, updated_by = 'AI_OPS_HITL_APPROVED'
        WHERE region = ?
        """,
        (backup_gateway, now_str, region)
    )
    rows_updated = cursor.rowcount
    conn.commit()
    conn.close()

    if rows_updated == 0:
        return f"WARNING: No routing rule found for region '{region}'."

    return (
        f"ACTION EXECUTED: Updated live routing config for '{region}' from '{failed_gateway}' "
        f"to '{backup_gateway}' at {now_str} (Audit: AI_OPS_HITL_APPROVED)."
    )