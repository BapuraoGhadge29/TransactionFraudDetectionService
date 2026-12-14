import os
from pathlib import Path

os.environ["FRAUD_DB_PATH"] = "data/test_fraud.db"
Path("data/test_fraud.db").unlink(missing_ok=True)

from app.agents import CoordinatorAgent, SuspiciousTransactionFinder
from app.database import seed_db
from app.mcp_client import MCPClient
from app.mcp_server import mcp_tool
from app.agents import SuspiciousTransactionExplanatoryAgent

seed_db()
finder = SuspiciousTransactionFinder()


def find(acc_no, amount, transaction_type):
    return finder.find({
        "acc_no": acc_no,
        "amount": amount,
        "type": transaction_type,
        "remarks": "test",
        "date": "2026-12-12T12:00:00",
    })


def test_high_value_rule():
    assert "RULE_HIGH_VALUE" in find("1001", 15000, "debit")["violated_rule_ids"]


def test_large_cash_deposit_rule():
    assert "RULE_LARGE_CASH_DEPOSIT" in find("1001", 6000, "cash_deposit")["violated_rule_ids"]


def test_large_cash_withdrawal_rule():
    assert "RULE_LARGE_CASH_WITHDRAWAL" in find("1001", 7000, "cash_withdrawal")["violated_rule_ids"]


def test_sudden_increase_rule():
    assert "RULE_SUDDEN_INCREASE" in find("1001", 5000, "debit")["violated_rule_ids"]


def test_normal_transaction_not_suspicious():
    result = find("1001", 500, "debit")
    assert result["violated_rule_ids"] == []


def test_unknown_account_returns_error():
    try:
        find("9999", 500, "debit")
        raise AssertionError("Unknown account should fail")
    except ValueError:
        pass


def test_coordinator_routes_through_langgraph_supervisor():
    explanatory = SuspiciousTransactionExplanatoryAgent(MCPClient(local_tool=mcp_tool))
    coordinator = CoordinatorAgent(finder, explanatory)

    detection = coordinator.route("/transaction/fraud", {
        "acc_no": "1001",
        "amount": 12000,
        "type": "debit",
        "remarks": "test",
    })

    assert detection["suspicious"] is True
    assert "RULE_HIGH_VALUE" in [
        rule["rule_id"] for rule in detection["violated_rules"]
    ]
