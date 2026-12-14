import json
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(os.getenv("FRAUD_DB_PATH", "data/fraud.db"))


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_connection()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS accounts (
        acc_no TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        balance REAL NOT NULL,
        dob TEXT,
        address TEXT
    );
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        acc_no TEXT NOT NULL,
        amount REAL NOT NULL,
        type TEXT NOT NULL,
        remarks TEXT,
        fraud_analysis TEXT NOT NULL DEFAULT '{}',
        FOREIGN KEY (acc_no) REFERENCES accounts(acc_no)
    );
    """)
    transaction_columns = conn.execute("PRAGMA table_info(transactions)").fetchall()
    column_names = {row["name"] for row in transaction_columns}
    transaction_id_column = next(
        row for row in transaction_columns if row["name"] == "transaction_id"
    )
    if transaction_id_column["type"].upper() != "INTEGER" or not transaction_id_column["pk"]:
        analysis_column = (
            "fraud_analysis" if "fraud_analysis" in column_names else "'{}'"
        )
        conn.execute("ALTER TABLE transactions RENAME TO transactions_legacy")
        conn.execute("""
        CREATE TABLE transactions (
            transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            acc_no TEXT NOT NULL,
            amount REAL NOT NULL,
            type TEXT NOT NULL,
            remarks TEXT,
            fraud_analysis TEXT NOT NULL DEFAULT '{}',
            FOREIGN KEY (acc_no) REFERENCES accounts(acc_no)
        )
        """)
        conn.execute(f"""
        INSERT INTO transactions (date, acc_no, amount, type, remarks, fraud_analysis)
        SELECT date, acc_no, amount, type, remarks, {analysis_column}
        FROM transactions_legacy
        ORDER BY rowid
        """)
        conn.execute("DROP TABLE transactions_legacy")
    elif "fraud_analysis" not in column_names:
        conn.execute(
            "ALTER TABLE transactions "
            "ADD COLUMN fraud_analysis TEXT NOT NULL DEFAULT '{}'"
        )
    conn.commit()
    conn.close()


def seed_db():
    init_db()
    conn = get_connection()
    conn.execute("INSERT OR IGNORE INTO accounts VALUES (?, ?, ?, ?, ?)",
                 ("1001", "Alice Shah", 50000.0, "1990-05-10", "Pune"))
    conn.execute("INSERT OR IGNORE INTO accounts VALUES (?, ?, ?, ?, ?)",
                 ("1002", "Ravi Kumar", 25000.0, "1987-08-22", "Mumbai"))
    if conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0:
        now = datetime.utcnow()
        seed = [
            ((now - timedelta(hours=72)).isoformat(), "1001", 800.0, "debit", "grocery"),
            ((now - timedelta(hours=48)).isoformat(), "1001", 1200.0, "debit", "bill"),
            ((now - timedelta(hours=24)).isoformat(), "1001", 900.0, "debit", "fuel"),
            ((now - timedelta(hours=12)).isoformat(), "1002", 300.0, "debit", "coffee"),
            ((now - timedelta(hours=8)).isoformat(), "1002", 400.0, "debit", "fuel"),
        ]
        conn.executemany(
            "INSERT INTO transactions (date, acc_no, amount, type, remarks) "
            "VALUES (?, ?, ?, ?, ?)",
            seed,
        )
    conn.commit()
    conn.close()


def get_account(acc_no: str):
    conn = get_connection()
    row = conn.execute("SELECT * FROM accounts WHERE acc_no = ?", (acc_no,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_transaction(transaction_id: int):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT transaction_id, acc_no, amount, type, date, remarks, fraud_analysis "
            "FROM transactions WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()
        if row is None:
            return None
        transaction = dict(row)
        transaction["fraud_analysis"] = json.loads(transaction["fraud_analysis"])
        return transaction
    finally:
        conn.close()


def save_fraud_analysis(transaction_id: int, fraud_analysis: dict):
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE transactions SET fraud_analysis = ? WHERE transaction_id = ?",
            (json.dumps(fraud_analysis), transaction_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_transaction_history(
    acc_no: str,
    hours: int = 72,
    reference_date: datetime | None = None,
):
    conn = get_connection()
    if reference_date is None:
        cutoff = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        rows = conn.execute(
            "SELECT * FROM transactions WHERE acc_no = ? AND date >= ? ORDER BY date DESC",
            (acc_no, cutoff),
        ).fetchall()
    else:
        cutoff = (reference_date - timedelta(hours=hours)).isoformat()
        rows = conn.execute(
            "SELECT * FROM transactions WHERE acc_no = ? AND date >= ? AND date <= ? "
            "ORDER BY date DESC",
            (acc_no, cutoff, reference_date.isoformat()),
        ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def save_transaction(transaction: dict):
    conn = get_connection()
    conn.execute("PRAGMA busy_timeout=5000")
    try:
        cursor = conn.execute(
            "INSERT INTO transactions "
            "(date, acc_no, amount, type, remarks, fraud_analysis) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                transaction["date"],
                transaction["acc_no"],
                transaction["amount"],
                transaction["type"],
                transaction.get("remarks", ""),
                json.dumps(transaction["fraud_analysis"]),
            ),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()
