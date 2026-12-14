import os
import sqlite3
from pathlib import Path

os.environ["FRAUD_DB_PATH"] = "data/test_api.db"
Path("data/test_api.db").unlink(missing_ok=True)

from fastapi.testclient import TestClient
import httpx

from app.main import app
from app.database import get_transaction, save_transaction
import app.database as database
from app.mcp_client import MCPClient

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_fraud_endpoint():
    response = client.post("/transaction/fraud", json={
        "acc_no": "1001",
        "amount": 12000,
        "type": "debit",
        "remarks": "unusual transfer",
    })
    assert response.status_code == 200
    body = response.json()
    assert body["suspicious"] is True
    assert isinstance(body["transaction_id"], int)
    assert "RULE_HIGH_VALUE" in [rule["rule_id"] for rule in body["violated_rules"]]

    next_response = client.post("/transaction/fraud", json={
        "acc_no": "1001",
        "amount": 12000,
        "type": "debit",
    })
    assert next_response.json()["transaction_id"] == body["transaction_id"] + 1


def test_explanation_endpoint_has_guarded_output():
    detection = client.post("/transaction/fraud", json={
        "acc_no": "1001", "amount": 6000, "type": "cash_deposit",
    }).json()
    response = client.post("/transaction/fraud/explain", json={
        "transaction_id": detection["transaction_id"],
    })
    assert response.status_code == 200
    body = response.json()
    assert "cash deposit amount 6000.00 exceeded" in body["summary"]
    assert "acc_no" not in body
    assert body["violated_rules"]

    response = client.post("/transaction/fraud/explain", json={
        "transaction_id": 99999999,
    })
    assert response.status_code == 404


def test_explanation_rebuilds_legacy_transaction_analysis():
    transaction_id = save_transaction({
        "acc_no": "1001",
        "amount": 12000,
        "type": "debit",
        "date": "2026-12-14T09:00:00",
        "fraud_analysis": {},
    })

    response = client.post("/transaction/fraud/explain", json={
        "transaction_id": transaction_id,
    })

    assert response.status_code == 200
    assert "RULE_HIGH_VALUE" in [
        rule["rule_id"] for rule in response.json()["violated_rules"]
    ]
    stored_rule_ids = get_transaction(transaction_id)[
        "fraud_analysis"
    ]["violated_rule_ids"]
    assert "RULE_HIGH_VALUE" in stored_rule_ids


def test_legacy_string_transaction_ids_are_migrated(tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.execute("""
        CREATE TABLE transactions (
            transaction_id TEXT PRIMARY KEY,
            date TEXT NOT NULL,
            acc_no TEXT NOT NULL,
            amount REAL NOT NULL,
            type TEXT NOT NULL,
            remarks TEXT
        )
    """)
    conn.execute(
        "INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?)",
        ("TX-LEGACY-1", "2026-12-14T09:00:00", "1001", 12000, "debit", "test"),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(database, "DB_PATH", legacy_db)

    database.init_db()
    migrated = database.get_transaction(1)

    assert migrated is not None
    assert migrated["amount"] == 12000
    assert migrated["fraud_analysis"] == {}


def test_mcp_tool():
    response = client.post("/mcp/tools/explain_rule", json={
        "rule_id": "RULE_HIGH_VALUE",
        "rule_name": "High Value",
        "institution_context": "financial-fraud-review",
    })
    assert response.status_code == 200
    assert "threshold" in response.json()["explanation"].lower()


def test_mcp_client_calls_server_payload():
    def mock_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/mcp/tools/explain_rule"
        return httpx.Response(
            200,
            json={"rule_id": "RULE_HIGH_VALUE", "explanation": "High-value threshold explanation."},
        )

    mcp_client = MCPClient(
        base_url="http://mcp.test",
        transport=httpx.MockTransport(mock_handler),
    )
    result = mcp_client.explain_rule({
        "rule_id": "RULE_HIGH_VALUE",
        "rule_name": "High Value",
        "institution_context": "financial-fraud-review",
    })
    assert "threshold" in result.lower()
