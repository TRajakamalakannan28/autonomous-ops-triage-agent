import sqlite3
import random
import os
from datetime import datetime, timedelta

os.makedirs("data", exist_ok=True)
conn = sqlite3.connect("data/company_ops.db")
cursor = conn.cursor()

# 1. Live Gateway Routing Rules Table (Real action inge dhaan nadakkum)
cursor.execute("DROP TABLE IF EXISTS gateway_routing_rules")
cursor.execute("""
CREATE TABLE gateway_routing_rules (
    region TEXT PRIMARY KEY,
    primary_gateway TEXT,
    status TEXT,
    updated_at TEXT,
    updated_by TEXT
)
""")

now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
initial_rules = [
    ("North", "Razorpay", "ACTIVE", now_str, "SYSTEM_INIT"),
    ("South", "Razorpay", "ACTIVE", now_str, "SYSTEM_INIT"),
    ("East", "UPI", "ACTIVE", now_str, "SYSTEM_INIT"),
    ("West", "Stripe", "ACTIVE", now_str, "SYSTEM_INIT"),
]
cursor.executemany("INSERT INTO gateway_routing_rules VALUES (?, ?, ?, ?, ?)", initial_rules)

# 2. 1,00,000 Orders Table with Customer PII
cursor.execute("DROP TABLE IF EXISTS orders")
cursor.execute("""
CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    timestamp TEXT,
    region TEXT,
    payment_gateway TEXT,
    status TEXT,
    amount REAL,
    error_code TEXT,
    customer_email TEXT,
    customer_phone TEXT
)
""")

random.seed(42)
regions = ["North", "South", "East", "West"]
gateways = ["Razorpay", "Stripe", "UPI"]
base_time = datetime.now() - timedelta(hours=6)

print("Generating 1,00,000 enterprise order records...")
records = []
for i in range(1, 100001):
    ts = (base_time + timedelta(milliseconds=i * 216)).strftime("%Y-%m-%d %H:%M:%S")
    region = random.choice(regions)
    gateway = random.choice(gateways)
    amount = round(random.uniform(199.0, 8999.0), 2)
    email = f"customer{i}@example.com"
    phone = f"+9198{random.randint(10000000, 99999999)}"

    # Incident pattern: South region-la Razorpay 88% fail aagudhu
    if region == "South" and gateway == "Razorpay":
        if random.random() < 0.88:
            status = "FAILED"
            error_code = "ERR_GATEWAY_TIMEOUT"
        else:
            status = "SUCCESS"
            error_code = None
    else:
        if random.random() < 0.985:
            status = "SUCCESS"
            error_code = None
        else:
            status = "FAILED"
            error_code = "ERR_BANK_DECLINE"

    records.append((100000 + i, ts, region, gateway, status, amount, error_code, email, phone))

cursor.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", records)

# 3. Indexes for fast analytics at scale
cursor.execute("CREATE INDEX idx_region_gateway_status ON orders(region, payment_gateway, status)")
cursor.execute("CREATE INDEX idx_error_code ON orders(error_code)")

conn.commit()
conn.close()
print("Done! 1,00,000 orders + gateway_routing_rules created with indexes.")