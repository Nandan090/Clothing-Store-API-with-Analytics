import os
import time
import psycopg

DATABASE_URL = os.getenv("DATABASE_URL")

def get_conn():
    """
    Try to connect to the database multiple times.
    NEVER return None.
    """
    for attempt in range(1, 6):
        try:
            conn = psycopg.connect(DATABASE_URL, autocommit=True)
            print("INFO: DB connection successful.")
            return conn
        except Exception:
            print("WARNING: DB not ready, retrying...")
            time.sleep(1)
    # 🔥 CRITICAL FIX: never return None
    raise RuntimeError("ERROR: Could not connect to database after retries")

def migrate_schema():
    """
    Create / update database schema
    """
    with open("/code/db/schema.sql") as f:
        schema_sql = f.read()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(schema_sql)
        print("INFO: DB Schema migrated.")

def seed_sample_data():
    """
    Seed sample data only if tables are empty
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM categories LIMIT 1")
        if cur.fetchone():
            print("INFO: Tables not empty, skip data seed.")
            return
        with open("/code/db/sample_data.sql") as f:
            data_sql = f.read()
            cur.execute(data_sql)
            print("INFO: Sample data inserted.")
for attempt in range(1, 11):  # Try 10 times instead of 5
    # ...
    time.sleep(2)  # Wait 2 seconds instead of 1