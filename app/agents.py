import os
from datetime import datetime
from typing import Literal, TypedDict

from app.database import get_account, get_transaction_history, save_transaction
from app.guardrails import sanitize_account_data
from app.rag import RuleRAG

try:
    from langgraph.graph import END, START, StateGraph
except ImportError:
    END = "END"
    START = "START"
    StateGraph = None


class FraudState(TypedDict, total=False):
    transaction: dict
    account: dict
    history: list[dict]
    violated_rule_ids: list[str]
    violated_rules: list[dict]


class SupervisorState(TypedDict, total=False):
    route: str
    transaction_payload: dict
    transaction_result: dict
    document_result: dict
    next_agent: Literal["transaction", "document", "finish"]
    final_response: dict


class SuspiciousTransactionFinder:
    def __init__(self):
        self.rag = RuleRAG()

    def find(self, payload: dict, exclude_transaction_id: int | None = None) -> dict:
        transaction = dict(payload)
        acc_no = str(transaction["acc_no"])
        amount = float(transaction["amount"])
        transaction_type = str(transaction.get("type", transaction.get("transaction_type", ""))).lower()

        account = get_account(acc_no)
        if account is None:
            raise ValueError(f"Unknown account: {acc_no}")

        analysis_time = datetime.utcnow()
        if exclude_transaction_id:
            transaction_date = transaction["date"]
            analysis_time = (
                transaction_date
                if isinstance(transaction_date, datetime)
                else datetime.fromisoformat(transaction_date)
            )
        history = get_transaction_history(
            acc_no,
            reference_date=analysis_time if exclude_transaction_id else None,
        )
        if exclude_transaction_id:
            history = [
                row for row in history
                if row["transaction_id"] != exclude_transaction_id
            ]
        violated = []
        evidence = {}

        high_value_threshold = float(os.getenv("HIGH_VALUE_THRESHOLD", "10000"))
        cash_threshold = float(os.getenv("CASH_THRESHOLD", "5000"))

        if amount > high_value_threshold:
            violated.append("RULE_HIGH_VALUE")
            evidence["RULE_HIGH_VALUE"] = {
                "amount": amount,
                "threshold": high_value_threshold,
            }

        if "deposit" in transaction_type and "cash" in transaction_type and amount > cash_threshold:
            violated.append("RULE_LARGE_CASH_DEPOSIT")
            evidence["RULE_LARGE_CASH_DEPOSIT"] = {
                "amount": amount,
                "threshold": cash_threshold,
            }
        if ("withdraw" in transaction_type or "withdrawal" in transaction_type) and "cash" in transaction_type and amount > cash_threshold:
            violated.append("RULE_LARGE_CASH_WITHDRAWAL")
            evidence["RULE_LARGE_CASH_WITHDRAWAL"] = {
                "amount": amount,
                "threshold": cash_threshold,
            }

        recent = history[:20]
        micro = [row for row in recent if 800 <= float(row["amount"]) < 1000]
        if 800 <= amount < 1000:
            micro.append({"amount": amount})
        if len(micro) >= 3:
            violated.append("RULE_MULTIPLE_BELOW_THRESHOLD")
            evidence["RULE_MULTIPLE_BELOW_THRESHOLD"] = {
                "matching_transaction_count": len(micro),
                "window_size": 20,
                "amount_minimum": 800,
                "amount_maximum": 1000,
                "required_count": 3,
            }

        historical_amounts = [float(row["amount"]) for row in history if row["amount"]]
        if historical_amounts:
            average = sum(historical_amounts) / len(historical_amounts)
            if amount > 3 * average:
                violated.append("RULE_SUDDEN_INCREASE")
                evidence["RULE_SUDDEN_INCREASE"] = {
                    "amount": amount,
                    "historical_average": average,
                    "multiplier": 3,
                }

        recent_hour = [
            row for row in history
            if self._in_last_hour(row.get("date"), reference_time=analysis_time)
        ]
        if len(recent_hour) + 1 > 5:
            violated.append("RULE_UNUSUAL_FREQUENCY")
            evidence["RULE_UNUSUAL_FREQUENCY"] = {
                "transaction_count": len(recent_hour) + 1,
                "window_hours": 1,
                "maximum_count": 5,
            }

        violated = list(dict.fromkeys(violated))
        return {
            "transaction": transaction,
            "account": account,
            "history": history,
            "violated_rule_ids": violated,
            "violated_rules": self.rag.retrieve(violated),
            "rule_evidence": evidence,
        }

    @staticmethod
    def _in_last_hour(date_text: str, reference_time: datetime | None = None) -> bool:
        try:
            date = datetime.fromisoformat(date_text)
            elapsed = ((reference_time or datetime.utcnow()) - date).total_seconds()
            return 0 <= elapsed <= 3600
        except (TypeError, ValueError):
            return False


class SuspiciousTransactionExplanatoryAgent:
    def __init__(self, mcp_tool):
        self.mcp_tool = mcp_tool

    def explain(self, payload: dict) -> dict:
        rules = payload.get("violated_rules", [])
        summaries = []
        for rule in rules:
            outbound = {
                "rule_id": rule["rule_id"],
                "rule_name": rule["name"],
                "institution_context": "financial-fraud-review",
            }
            detail = self.mcp_tool.explain_rule(outbound)
            evidence = self._format_evidence(rule["rule_id"], rule.get("evidence", {}))
            rationale = sanitize_account_data(rule["explanation"])
            detail = sanitize_account_data(detail)
            rule["explanation"] = f"{rationale} Observed evidence: {evidence} {detail}"
            summaries.append(f"{rule['name']}: {evidence} {detail}")

        if not summaries:
            summary = "No stored fraud-rule analysis is available for this transaction."
        else:
            summary = (
                f"Transaction {payload['transaction_id']} was marked suspicious "
                f"(amount {float(payload['amount']):.2f}, type {payload['type']}, "
                f"date {payload['date']}) because: " + " ".join(summaries)
            )
            summary = sanitize_account_data(summary)

        return {
            "transaction_id": payload.get("transaction_id", "unknown"),
            "amount": payload["amount"],
            "type": payload["type"],
            "date": payload["date"],
            "summary": summary,
            "violated_rules": rules,
        }

    @staticmethod
    def _format_evidence(rule_id: str, evidence: dict) -> str:
        if rule_id in {"RULE_HIGH_VALUE", "RULE_LARGE_CASH_DEPOSIT", "RULE_LARGE_CASH_WITHDRAWAL"}:
            label = "amount"
            if rule_id == "RULE_LARGE_CASH_DEPOSIT":
                label = "cash deposit amount"
            elif rule_id == "RULE_LARGE_CASH_WITHDRAWAL":
                label = "cash withdrawal amount"
            return (
                f"{label} {float(evidence['amount']):.2f} exceeded the configured "
                f"threshold {float(evidence['threshold']):.2f}."
            )
        if rule_id == "RULE_MULTIPLE_BELOW_THRESHOLD":
            return (
                f"{evidence['matching_transaction_count']} transactions in the most "
                f"recent {evidence['window_size']} had amounts from "
                f"{evidence['amount_minimum']} up to (but not including) "
                f"{evidence['amount_maximum']}; at least {evidence['required_count']} "
                "such transactions trigger this rule."
            )
        if rule_id == "RULE_SUDDEN_INCREASE":
            average = float(evidence["historical_average"])
            multiplier = float(evidence["multiplier"])
            return (
                f"amount {float(evidence['amount']):.2f} exceeded {multiplier:g} times "
                f"the historical average {average:.2f} "
                f"(comparison threshold {average * multiplier:.2f})."
            )
        if rule_id == "RULE_UNUSUAL_FREQUENCY":
            return (
                f"{evidence['transaction_count']} transactions occurred within "
                f"{evidence['window_hours']} hour; the maximum is "
                f"{evidence['maximum_count']}."
            )
        return "The recorded evidence met this rule's detection criteria."


class CoordinatorAgent:
    def __init__(self, finder, explanatory):
        self.finder = finder
        self.explanatory = explanatory
        self.graph = self._build_graph() if StateGraph is not None else None

    def route(self, route: str, payload: dict) -> dict:
        if route not in {"/transaction/fraud", "/transaction/fraud/explain"}:
            raise ValueError("Unknown route")

        if self.graph is not None:
            initial_state = {
                "route": route,
                "transaction_payload": dict(payload),
            }
            final_state = self.graph.invoke(initial_state)
            return final_state["final_response"]

        return self._manual_route(route, payload)

    def _build_graph(self):
        builder = StateGraph(SupervisorState)

        builder.add_node("supervisor", self._supervisor_node)
        builder.add_node("transaction", self._transaction_node)
        builder.add_node("document", self._document_node)
        builder.add_node("finish", self._finish_node)

        builder.add_edge(START, "supervisor")
        builder.add_conditional_edges(
            "supervisor",
            self._route_supervisor,
            {
                "transaction": "transaction",
                "document": "document",
                "finish": "finish",
            },
        )
        builder.add_edge("transaction", "supervisor")
        builder.add_edge("document", "supervisor")
        builder.add_edge("finish", END)

        return builder.compile()

    @staticmethod
    def _route_supervisor(state: SupervisorState) -> str:
        return state["next_agent"]

    @staticmethod
    def _supervisor_node(state: SupervisorState) -> dict:
        route = state["route"]

        if route == "/transaction/fraud":
            if "transaction_result" not in state:
                return {"next_agent": "transaction"}
            return {"next_agent": "finish"}

        if route == "/transaction/fraud/explain":
            if "document_result" not in state:
                return {"next_agent": "document"}
            return {"next_agent": "finish"}

        return {"next_agent": "finish"}

    def _transaction_node(self, state: SupervisorState) -> dict:
        transaction = dict(state["transaction_payload"])
        if not transaction.get("date"):
            transaction["date"] = datetime.utcnow().isoformat()
        elif hasattr(transaction["date"], "isoformat"):
            transaction["date"] = transaction["date"].isoformat()

        result = self.finder.find(transaction)
        transaction_details = result["transaction"]
        transaction_id = save_transaction({
            "date": transaction_details["date"],
            "acc_no": transaction_details["acc_no"],
            "amount": transaction_details["amount"],
            "type": transaction_details["type"],
            "remarks": transaction_details.get("remarks", ""),
            "fraud_analysis": {
                "violated_rule_ids": result["violated_rule_ids"],
                "rule_evidence": result["rule_evidence"],
            },
        })

        transaction_result = {
            "transaction_id": transaction_id,
            "acc_no": transaction_details["acc_no"],
            "suspicious": bool(result["violated_rules"]),
            "violated_rules": result["violated_rules"],
        }
        return {"transaction_result": transaction_result}

    def _document_node(self, state: SupervisorState) -> dict:
        document_result = self.explanatory.explain(state["transaction_payload"])
        return {"document_result": document_result}

    @staticmethod
    def _finish_node(state: SupervisorState) -> dict:
        final_response = state.get("document_result") or state.get("transaction_result")
        return {"final_response": final_response or {"status": "Task completed."}}

    def _manual_route(self, route: str, payload: dict) -> dict:
        if route == "/transaction/fraud":
            state = self._supervisor_node({
                "route": route,
                "transaction_payload": payload,
            })
            if state["next_agent"] == "transaction":
                transaction_state = self._transaction_node({
                    "route": route,
                    "transaction_payload": payload,
                })
                return transaction_state["transaction_result"]
        if route == "/transaction/fraud/explain":
            return self._document_node({
                "route": route,
                "transaction_payload": payload,
            })["document_result"]
        raise ValueError("Unable to process route")
